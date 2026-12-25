// Helper invariants for stream_props.sv: what the registers of the lane have to do with
// each other and with the bits that are still on their way. They look inside the lane
// (open_lane.py) and are proved together with the statement, so they assume nothing.
//
// The sender starts a symbol when its bit clock `R_acc` runs out. The receiver counts the
// same period in `R_ph`, and an edge sets it. So the two clocks differ by less than one
// clock, `lag`, and the receiver samples every symbol once, before the next one starts.
// `todo` says that the symbol on the line is not sampled yet. `kind` says what it is.
  localparam [1:0] NONE = 0, DATA = 1, STUFFBIT = 2, CRCBIT = 3;
  localparam [4:0] LASTPOS = NPRE + 1;
  wire tick = R_mode[0] && R_acc[23:8] == 16'd0;
  wire go = tick && !R_half;                // a new symbol starts
  reg [1:0] kind = NONE;
  reg [4:0] pos = 0;                        // bits taken from the queue, up to NPRE + 1
  always @(posedge clock) begin
    if (init) begin
      kind <= NONE; pos <= 0;
    end else begin
      if (go) begin
        kind <= R_stuff_pend ? STUFFBIT
              : (R_emitting || (R_emit_pend && R_emit_pos == 0)) ? CRCBIT
              : R_qcnt != 0 ? DATA : NONE;
        if (!R_stuff_pend && !R_emitting && !(R_emit_pend && R_emit_pos == 0) && R_qcnt != 0
            && pos != LASTPOS) pos <= pos + 1'b1;
      end
    end
  end
  wire [23:0] CTRL = {IDLE_BITS, 2'd0, KINDBITS, 1'b0, STUFFBITS, 3'd0, WIDTH};
  wire quiet = pos != 0 && kind == NONE;    // the stream has left the line
  wire [4:0] before = begun && pos < NPRE ? NPRE - pos : 5'd0;  // preamble still queued
  // Something that is not the preamble is on the line. With SN = 1 the one bit of the NRZ
  // preamble gets a stuff bit too.
  wire past = pos == LASTPOS || (pos == NPRE && kind != DATA);
  wire data_out = kind == DATA && pos == LASTPOS && !whole;
`ifdef MARK
  reg waiting = 1;                          // no data has been queued behind the preamble
  always @(posedge clock) if (init) waiting <= 1; else if (cmd_tx_push && begun) waiting <= 0;
`endif
  wire [31:0] filled = (32'd1 << R_qcnt) - 32'd1;
  wire [31:0] poly_l = PRESET ? R_poly_b : R_poly_a, init_l = PRESET ? R_init_b : R_init_a,
      xor_l = PRESET ? R_xorout_b : R_xorout_a;

  // ---------------------------------------------------------- setup
  always @(*) if (!init) begin
    assert (t <= 4'd10 && (run || (!begun && !ended)));
    if (t > 0) assert (R_ldiv == LDIV); else assert (R_ldiv == 24'h200);
    assert (R_ctrl == (t > 1 ? CTRL : 24'd0) && R_ctrl_b == (t > 2 ? {1'b0, WIDTH} : 6'd0));
    if (t > 3) assert (R_sync == SYNCW);
    if (t > 4) assert (poly_l == POLY);
    if (t > 5) assert (init_l == INIT);
    if (t > 6) assert (xor_l == XOROUT);
    assert (R_mode == (t > 7 ? MODE : 15'd0));
    assert (R_line == 0);
    assert (R_armed == run);
    assert (R_bcnt <= 6'd31 && (run || R_bcnt == 0));
    assert (left <= 6'd31);
    if (R_bcnt < 32) assert ((R_buf >> R_bcnt) == 0);
  end

`ifdef RX_REFERENCE
  // ---------------------------------------------------------- the CRC of what arrives
  always @(*) if (!init) begin
    assert ((R_crc_rx & ~used) == 0);
    if (t > 8) assert (R_rx_sel == PRESET && R_crc_rx == (rx_now << (6'd32 - w)));
    assert ((rx_now >> (w - 6'd1) >> 1) == 0 && (rx >> (w - 6'd1) >> 1) == 0);
    if (!run) assert (!arrived);
    if (t <= 8) assert (rx == first || t == 0);
  end
`endif

`ifdef RXCRC
  always @(*) if (!init) assert (R_synced == run);
`else
  wire late = R_acc == 24'h100;             // the clock after a tick
`ifdef MANCHESTER
  wire man = 1;
`else
  wire man = 0;
`endif
  // ---------------------------------------------------------- the two bit clocks
`ifdef MANCHESTER
  wire man = 1;
`else
  wire man = 0;
`endif
  wire [23:0] lag = R_ph >= R_acc ? R_ph - R_acc : R_ph + period - R_acc;
  wire [24:0] ahead = {1'b0, R_acc} + lag;
  wire todo = ahead[24:8] >= {1'b0, period[23:9]};
  wire first_clock = {1'b0, R_acc} + 25'h100 >= {1'b0, period};
  always @(*) if (!init) begin
    assert (R_acc < period && R_ph < period);
    if (t <= 8) assert (R_acc == 0 && R_ph == 0 && !R_half);
    if (t > 8) assert (lag <= 24'h100);
    if (t > 0 && pos == 0) assert (R_out_p);
    if (t == 9 || (run && pos == 0)) assert (R_prev);
    if (t == 9) assert (first_clock);
    if (t > 8 && !first_clock) assert (R_prev == R_out_p);
  end

  // `ago` counts from the last event, and stays the same while a symbol lasts.
  wire [19:0] ago_clocks = event_now ? 20'd0 : gap;
  wire [28:0] ago = {1'b0, ago_clocks, 8'd0} + R_acc;
  wire [24:0] so_far = man && !R_half ? symbol : period;    // of this symbol, at most
  reg tick_was = 0;
  always @(posedge clock) tick_was <= !init && tick;

  // ---------------------------------------------------------- the queue
  always @(*) if (!init) begin
    assert (R_ql0 == 0 && R_ql1 == 0);
    assert (R_qcnt <= 32 && R_qs == ((MODE & STUFF) ? filled : 32'd0) && (R_q & ~filled) == 0);
    assert (!begun || pos != 0 || R_qcnt >= NPRE);
    if (!begun) assert (R_qcnt == 0 && pos == 0 && !dry);
    if (pos != 0) assert (begun && run);
    assert (pos <= LASTPOS && (pos != 0 || kind == NONE));
    if (pos != 0 && !past) assert (kind == DATA && R_qcnt >= NPRE - pos);
`ifdef MARK
    if (!begun) assert (!marked);
    if (!marked) assert (waiting);
    if (!marked) assert (R_qcnt == (begun && !past ? NPRE - pos : 0) && nrest == 0 && (!past || quiet));
    assert (R_rst_next == (t > 8 && (!begun || (marked && waiting))));
    if (waiting && begun) assert (R_qcnt == before && nrest == 0 && !(past && !quiet));
    if (!waiting && !past) assert (R_qcnt > before);
    assert (R_qf == ((begun && pos == 0 ? 32'd1 : 32'd0)
                     | (marked && !waiting && !past ? 32'd1 << (NPRE - pos) : 32'd0)));
`else
    assert (R_rst_next == (t > 8 && !begun));
    assert (R_qf == (begun && pos == 0 ? 32'd1 : 32'd0));
`endif
    if (R_rst_next) assert (R_rst_preset == PRESET);
    assert (R_qfp == (PRESET ? R_qf : 32'd0));
    if (quiet) assert (dry && ended && nrest == 0 && st_status[0]);
    if (begun && before != 0) assert ((R_q[15:0] & ((16'd1 << before) - 16'd1)) == (PRE >> pos));
    // The bits that have not arrived: the one on the line and the queue.
    assert (nrest == R_qcnt - before + data_out);
    if (!begun) assert (nrest == 0 && !arrived);
    if (!quiet && !data_out) assert ((rest & ((48'd1 << nrest) - 48'd1)) == (R_q >> before));
    if (data_out) assert ((rest & ((48'd1 << nrest) - 48'd1)) == {15'd0, R_q, on_line});
    assert (room == st_tx_room || (tick_was && room + 6'd1 == st_tx_room));
    if (begun && !quiet) begin
      if (pos == 0 || (kind == DATA && !past)) assert (ago < so_far);
      else if (kind == STUFFBIT) assert (ago < symbol + so_far);
      else assert (ago < (whole ? {4'd0, symbol} : symbol * (1 + EXTRA) + so_far));
    end
`ifndef CRC
    assert (!R_emit_pend && !R_emitting && kind != CRCBIT);
`endif
  end

  // ---------------------------------------------------------- the line
  // The value of the bit on its way, until it is sampled. `half1`: the first half of a
  // Manchester bit is on the line. `whole`: the receiver has all of the symbol.
`ifdef MANCHESTER
  wire on_line = R_half ^ (`CODEC == 3) ^ R_out_p;
  wire half1 = R_half;
`else
  wire on_line = `CODEC == 1 ? ~(R_out_p ^ R_nrzi_prev) : R_out_p;
  wire half1 = 0;
`endif
  wire whole = !half1 && !todo;
  always @(*) if (!init) begin
    if (pos == 0) assert (R_nrzi && R_nrzi_prev && !arrived);
    if (pos == 0 || !run) assert (!R_synced);
    if (!R_synced) assert (R_bcnt == 0 && !arrived);
`ifndef MANCHESTER
    assert (!R_half);
    if (`CODEC == 1 && !quiet && t > 0) assert (R_nrzi == R_out_p);
    if (`CODEC == 1 && !todo && t > 9) assert (R_nrzi_prev == R_out_p);
    // One sample of the idle line comes before the first bit: the 1 of the pattern.
    if (pos == 0) assert ((R_sr & R_sr_valid) == R_sr_valid);
    if (run && pos == 0) assert (todo || R_sr_valid[0] || (!begun && R_acc < 24'h100));
    if (pos == 1 && !past) begin
      assert (!R_out_p && R_synced == whole);
      if (!whole) assert (R_nrzi_prev && R_sr_valid[0] && R_sr[0]);
    end
    if (past) assert (R_synced);
`else
    if (R_half && !quiet && t > 0) assert (R_sec_p == (pos == 0 ? R_out_p : ~R_out_p));
    // What the receiver has of the symbol: nothing, its first half, or all of it.
    if (pos == 0) begin
      assert (R_sr_valid == 0 && (!R_mh_have || R_mh_first));
      if (run) assert (todo || R_mh_have || (!begun && R_acc < 24'h100));
    end else if (!quiet) begin
      // Halves come in pairs once the preamble has shown where a bit starts. With the
      // IEEE code the idle line and its first half look like a 0, and then it is right.
      if (none) assert (paired ? !R_mh_have : R_mh_have && R_mh_first);
      if (one) assert (`CODEC == 2 && pos == 1 ? !R_mh_have : R_mh_have && R_mh_first == (half1 ^ !R_out_p));
      if (whole) assert (paired ? !R_mh_have : R_mh_have && R_mh_first);
    end
    if (pos != 0 && !past) begin
      assert (on_line == PRE[pos - 1]);
      assert (R_sr_valid == (`CODEC == 2 && pos == 1 && one ? 16'd1 : (16'd1 << got) - 16'd1));
      for (j = 0; j < 16; j = j + 1)
        if (R_sr_valid[j])
          assert (R_sr[j] == (`CODEC == 2 && (j + 1 == got || got == 0) ? 1'b0 : PRE[got - 1 - j]));
    end
    assert (R_synced == (past || (pos == NPRE && whole)));
`endif
  end
`ifdef MANCHESTER
  integer j;
  wire none = half1 && todo, one = half1 != todo;
  wire [4:0] got = pos - !whole;            // bits of the preamble the receiver has
  wire paired = `CODEC == 3 ? got != 0 : got > 1;
`endif

  // ---------------------------------------------------------- the stuffing
  // The receiver's run is the sender's run, without the symbol that is not sampled yet.
`ifdef STUFFED
  function due(input [3:0] c, input l);
    due = c == {1'b0, SN} && (`KIND == 0 ? l : `KIND == 1 ? !l : 1'b1);
  endfunction
  wire [3:0] next_cnt = on_line == R_dlast ? (R_dcnt == 15 ? 4'd15 : R_dcnt + 4'd1) : 4'd1;
  always @(*) if (!init) begin
    if (pos == 0) assert (R_run_cnt == 0);
    if (pos == 0 || quiet) assert (!R_stuff_pend);
    if (kind == STUFFBIT) assert (!R_stuff_pend);     // never two in a row
    if (!quiet) assert (!R_stuff_err);
    if (pos == 1 && !past) assert (R_run_cnt == 1);
    if (pos != 0 && !quiet) begin
      assert (R_stuff_pend == due(R_run_cnt, R_run_last));
      if (whole) assert (R_run_cnt == R_dcnt && R_run_last == R_dlast);
      else begin
        assert (R_run_last == on_line);
        if (R_synced) begin
          assert (R_run_cnt == (kind == STUFFBIT ? 4'd1 : next_cnt));
          assert ((kind == STUFFBIT) == due(R_dcnt, R_dlast));
          if (kind == STUFFBIT) assert (on_line != R_dlast);
        end
      end
    end
    if (R_synced && !quiet) assert (R_dcnt != 0);
  end
`else
  always @(*) if (!init) assert (!R_stuff_pend && kind != STUFFBIT && !R_stuff_err);
`endif

`ifdef CRC
  // ---------------------------------------------------------- the CRC that is sent
  wire [31:0] r_now = arrived && n != 0 ? step(r, bit_in) : r;
  wire [6:0] owed_now = owed - (arrived && of_crc);
  wire crc_out = kind == CRCBIT && !whole;
  wire [6:0] unsent = owed_now - crc_out;   // CRC bits that no symbol has carried yet
  wire [31:0] r_sent = data_out ? step(r_now, on_line) : r_now;
  wire waits = R_emit_pend, sends = R_emitting;
  wire [4:0] out_bit = owed_now > w ? owed_now - w - 7'd1 : owed_now - 7'd1;
  always @(*) if (!init) begin
    assert (unsent <= w && owed_now <= w + crc_out);
    assert ((r >> (w - 6'd1) >> 1) == 0);
    if (pos != 0) assert (R_tx_sel == PRESET);
`ifdef MARK
    if (pos == LASTPOS) assert (R_crc_tx == (r_sent << (6'd32 - w)));
    if (pos == 0) assert (R_tx_sel == PRESET || R_feed_on);
`else
    if (pos != 0) assert (R_crc_tx == (r_sent << (6'd32 - w)));
`endif
    if (pos == 0) assert (r == start || t == 0);
    if (pos <= NPRE && t != 0) assert (r_now == start);
    assert (!(waits && sends));
    if (!emitted) assert (!waits && !sends && owed == 0 && kind != CRCBIT && R_feed_on);
    else begin
      assert (begun && ended);
`ifdef MARK
      assert (pos == LASTPOS || (!past && R_qcnt > before && !waiting));
`endif
      if (waits) begin
        assert (unsent == w && !quiet);
        assert (R_emit_pos == R_qcnt && (pos != 0 || R_qcnt >= NPRE));
        if (R_qcnt != 0 || kind == NONE) assert (R_feed_on && kind != CRCBIT);
      end else begin
        assert (R_qcnt == 0 && nrest == 0 && !R_feed_on);
        if (!sends) assert (unsent == 0);
      end
      if (waits || sends) assert (R_emit_stuff == ((MODE & STUFF) != 0));
      if (sends) begin
        assert ((kind == CRCBIT || kind == STUFFBIT) && unsent != 0 && unsent < w);
        assert (R_emit_idx == w[4:0] - unsent[4:0] && R_emit_left == unsent[4:0]);
      end
      if (crc_out) assert (owed_now != 0 && on_line == v_now[out_bit]);
      // `crc emit` is possible again from the first clock of the last CRC bit.
      if (!was_ready && st_crc_emit_ready) assert (kind == CRCBIT && first_clock);
      if (was_ready) assert (st_crc_emit_ready || R_emit_pend);
    end
    if (ended && !emitted) assert (dry);
  end
  wire [31:0] v_now = r_now ^ last;
`endif
`endif
