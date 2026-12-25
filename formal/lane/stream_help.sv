// Helper invariants for stream_props.sv: what the registers of the lane have to do with
// each other and with the bits that are still on their way. They look inside the lane
// (open_lane.py) and are proved together with the statement, so they assume nothing.
//
// The picture, for a bit period of two clocks: at a tick the lane puts a symbol on its
// line. Two clocks later it samples that symbol, at the tick that sends the next one. So
// between two clocks exactly one symbol is on its way. `kind` says what it is.
  localparam [1:0] NONE = 0, DATA = 1, STUFFBIT = 2, CRCBIT = 3;
  localparam [4:0] LASTPOS = NPRE + 1;
  wire tick = R_mode[0] && R_acc[23:8] == 16'd0;
  wire go = tick && !R_half;                // a new symbol starts
  reg [1:0] kind = NONE;
  reg [4:0] pos = 0;                        // bits taken from the queue, up to NPRE + 1
  reg [1:0] age = 0;                        // clocks since the setup, up to 3
  always @(posedge clock) begin
    if (init) begin
      kind <= NONE; pos <= 0; age <= 0;
    end else begin
      if (run && age != 3) age <= age + 1'b1;
      if (go) begin
        kind <= R_stuff_pend ? STUFFBIT
              : (R_emitting || (R_emit_pend && R_emit_pos == 0)) ? CRCBIT
              : R_qcnt != 0 ? DATA : NONE;
        if (!R_stuff_pend && !R_emitting && !(R_emit_pend && R_emit_pos == 0) && R_qcnt != 0
            && pos != LASTPOS) pos <= pos + 1'b1;
      end
    end
  end
  wire [23:0] CTRL = {10'd0, KINDBITS, 1'b0, STUFFBITS, 3'd0, WIDTH};
  wire quiet = pos != 0 && kind == NONE;    // the stream has left the line
  wire [4:0] before = begun && pos < NPRE ? NPRE - pos : 5'd0;  // preamble still queued
  wire early = pos == 1 && kind == STUFFBIT;  // SN = 1: the preamble gets a stuff bit too
  wire data_out = kind == DATA && pos == LASTPOS;
  wire [31:0] filled = (32'd1 << R_qcnt) - 32'd1;
  wire [31:0] poly_l = PRESET ? R_poly_b : R_poly_a, init_l = PRESET ? R_init_b : R_init_a,
      xor_l = PRESET ? R_xorout_b : R_xorout_a;

  // ---------------------------------------------------------- setup
  always @(*) if (!init) begin
    assert (t <= 4'd10 && (run || (age == 0 && !begun && !ended)));
    if (t > 0) assert (R_ldiv == `LDIV); else assert (R_ldiv == 24'h200);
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

`ifdef RXCRC
  // ---------------------------------------------------------- the CRC of the input
  always @(*) if (!init) begin
    assert ((R_crc_rx & ~used) == 0);
    if (t > 8) assert (R_rx_sel == PRESET && R_crc_rx == (now << (6'd32 - w)));
    assert (R_synced == run);
    assert ((now >> (w - 6'd1) >> 1) == 0 && (r >> (w - 6'd1) >> 1) == 0);
    if (!run) assert (!arrived);
    if (t <= 8) assert (r == first || t == 0);
  end
`else
  wire late = R_acc == 24'h100;             // the clock after a tick
`ifdef MANCHESTER
  wire man = 1;
`else
  wire man = 0;
`endif
  // ---------------------------------------------------------- the queue
  always @(*) if (!init) begin
    assert (R_acc == 0 || R_acc == 24'h100);
    if (t <= 8) assert (R_acc == 0);
    if (t == 9) assert (R_acc == 24'h100);
    if (run) assert (age == 0 ? R_acc == 0 : age == 1 ? R_acc == 24'h100 : 1'b1);
    if (age == 2) assert (R_acc == 0);
    assert (R_ql0 == 0 && R_ql1 == 0);
    assert (R_qcnt <= 32 && R_qs == ((MODE & STUFF) ? filled : 32'd0) && (R_q & ~filled) == 0);
    assert (!begun || pos != 0 || R_qcnt > NPRE);
    if (!begun) assert (R_qcnt == 0 && pos == 0 && !dry);
    if (begun) assert (age != 0);
    if (pos != 0) assert (begun && age == 3);
    assert (pos <= LASTPOS && (pos != 0 || kind == NONE));
    if (pos != 0 && pos < LASTPOS && !early) assert (kind == DATA);
    if (pos != 0 && pos < LASTPOS) assert (R_qcnt > NPRE - pos);
    if (kind != DATA && kind != NONE) assert (pos == LASTPOS || early);
    assert (R_rst_next == (t > 8 && !begun));
    if (R_rst_next) assert (R_rst_preset == PRESET);
    assert (R_qf == (begun && pos == 0 ? 32'd1 : 32'd0));
    assert (R_qfp == (PRESET ? R_qf : 32'd0));
    if (quiet) assert (ended && R_qcnt == 0 && nrest == 0);
    if (begun && before != 0) assert ((R_q[15:0] & ((16'd1 << before) - 16'd1)) == (PRE >> pos));
    // The bits that have not arrived: the one on the line and the queue.
    assert (nrest == R_qcnt - before + data_out);
    if (!begun) assert (nrest == 0 && !arrived);
    if (!quiet && !data_out) assert ((rest & ((48'd1 << nrest) - 48'd1)) == (R_q >> before));
    if (data_out) assert ((rest & ((48'd1 << nrest) - 48'd1)) == {15'd0, R_q, on_line});
    if (dry && data_out) assert (since <= (man && !R_half ? 2 : 0) + !late);
    if (dry && !data_out && nrest != 0) assert (0);
`ifndef CRC
    assert (!R_emit_pend && !R_emitting && kind != CRCBIT);
`endif
  end

  // ---------------------------------------------------------- the line
  // The value of the bit on its way.
`ifdef MANCHESTER
  wire on_line = R_half ^ (`CODEC == 3) ^ R_out_p;
`else
  wire on_line = `CODEC == 1 ? ~(R_out_p ^ R_nrzi_prev) : R_out_p;
`endif
`ifdef MANCHESTER
  wire edge_seen = pos > 1 || (pos == 1 && (`CODEC == 2 || !R_half));
`else
  wire edge_seen = pos != 0;
`endif
  always @(*) if (!init) begin
    assert (R_ph == 0 || R_ph == 24'h100);
    if (t <= 8) assert (R_ph == 0);
    if (t > 0 && !edge_seen) assert (R_out_p);
    if (t == 9) assert (R_prev);
    if (run && !edge_seen) assert (R_prev);
    if (edge_seen && !quiet) begin
      if (late) assert (R_ph == 0 || R_prev != R_out_p);
      else assert (R_ph == 24'h100 && R_prev == R_out_p && !arrived);
    end
    if (pos == 0 && !arrived) assert (R_nrzi_prev);
    if (pos == 0) assert (R_nrzi && !arrived);
    if (pos == 0 || !run) assert (!R_synced);
    if (!R_synced) assert (R_bcnt == 0 && !arrived);
`ifndef MANCHESTER
    assert (!R_half);
    if (`CODEC == 1 && !quiet && t > 0) assert (R_nrzi == R_out_p);
    // One sample of the idle line comes before the first bit: the 1 of the pattern.
    if (pos == 0) begin
      assert ((R_sr & R_sr_valid) == R_sr_valid);
      if (age == 1) assert (R_ph == 24'h100 || R_sr_valid[0]);
    end
    if (run && pos <= 1 && !early && age >= 2) assert (R_sr_valid[0] && R_sr[0]);
    if (pos == 1 && !early) assert (!R_out_p && R_nrzi_prev && !R_synced);
    if (pos > 1 || early) assert (R_synced);
`else
    if (R_half && !quiet) assert (R_sec_p == (pos == 0 ? R_out_p : ~R_out_p));
    if (t <= 8) assert (!R_half);
    if (pos == 0 || (pos == 1 && R_half)) begin
      assert (R_sr_valid == 0 && (!R_mh_have || R_mh_first));
      if (age == 1) assert (R_ph == 24'h100 || R_mh_have);
      if (age >= 2) assert (R_mh_have);
    end
    if (pos == 1 && !R_half) assert (`CODEC == 2 ? !R_mh_have && R_sr_valid == 1 && !R_sr[0] : R_mh_have && R_mh_first && R_sr_valid == 0);
    if (pos == 2 && `CODEC == 2) assert (R_mh_have && R_mh_first && R_sr_valid == 1 && !R_sr[0]);
    if (!quiet && (pos > 2 || (pos == 2 && `CODEC == 3))) assert (R_half ? !R_mh_have : R_mh_have && R_mh_first != R_out_p);
    if (pos != 0 && pos < LASTPOS) assert (on_line == PRE[pos - 1]);
    if (pos > 2 && pos < LASTPOS || pos == 2 && `CODEC == 3) begin
      assert (R_sr_valid == (16'd1 << (pos - 5'd1)) - 16'd1);
      for (j = 0; j < 15; j = j + 1)
        if (j + 2 <= pos) assert (R_sr[j] == ((`CODEC == 2 && j + 2 == pos) ? 1'b0 : PRE[pos - 2 - j]));
    end
    assert (R_synced == (pos == LASTPOS));
`endif
  end
`ifdef MANCHESTER
  integer j;
`endif

  // ---------------------------------------------------------- the stuffing
  // The receiver's run is the sender's run without the symbol on the line.
`ifdef STUFFED
  function due(input [3:0] c, input l);
    due = c == {1'b0, SN} && (`KIND == 0 ? l : `KIND == 1 ? !l : 1'b1);
  endfunction
  wire [3:0] next_cnt = on_line == R_dlast ? (R_dcnt == 15 ? 4'd15 : R_dcnt + 4'd1) : 4'd1;
  always @(*) if (!init) begin
    if (pos == 0) assert (!R_stuff_pend && R_run_cnt == 0);
    if (pos != 0 && !quiet) begin
      assert (R_run_last == on_line);
      assert (R_stuff_pend == due(R_run_cnt, R_run_last));
    end
    if (pos == 1) assert (R_run_cnt == 1);
    if (!quiet) assert (!R_stuff_err);
    if ((pos > 1 || early) && !quiet) begin
      assert (R_run_cnt == (kind == STUFFBIT ? 4'd1 : next_cnt));
      assert ((kind == STUFFBIT) == due(R_dcnt, R_dlast));
      if (kind == STUFFBIT) assert (on_line != R_dlast);
    end
    if (R_synced && !quiet) assert (R_dcnt != 0);
  end
`else
  always @(*) if (!init) assert (!R_stuff_pend && kind != STUFFBIT && !R_stuff_err);
`endif

`ifdef CRC
  // ---------------------------------------------------------- the CRC that is sent
  wire [31:0] r_now = arrived && n != 0 ? step(r, bit_in) : r;
  wire [5:0] k_now = arrived && of_crc ? k + 6'd1 : k;
  wire [31:0] r_sent = data_out ? step(r_now, on_line) : r_now;
  wire [5:0] k_sent = k_now + (kind == CRCBIT);
  wire waits = R_emit_pend, sends = R_emitting;
  always @(*) if (!init) begin
    assert (k <= w && k_now <= w && k_sent <= w);
    assert ((r >> (w - 6'd1) >> 1) == 0);
    if (pos != 0) assert (R_tx_sel == PRESET);
    if (pos >= NPRE) assert (R_crc_tx == (r_sent << (6'd32 - w)));
    if (pos == 0) assert (r == start || t == 0);
    if (pos <= NPRE && t != 0) assert (r_now == start);
    if (pos <= 1) assert (k == 0);
    assert (!(waits && sends));
    if (!emitted) assert (!waits && !sends && k == 0 && kind != CRCBIT && R_feed_on);
    else begin
      assert (begun && ended);
      assert (waits ? k_sent == 0 && R_feed_on && (quiet == 0) : 1'b1);
      if (waits) assert (R_emit_pos == R_qcnt && (pos != 0 || R_qcnt > NPRE));
      if (!waits) assert (R_qcnt == 0 && nrest == 0 && !R_feed_on);
      if (sends) assert (kind == CRCBIT && k_sent < w && R_emit_idx == k_sent[4:0] && R_emit_left == w[4:0] - k_sent[4:0]);
      if (!waits && !sends) assert (k_sent == w);
      if (kind == CRCBIT) assert (!waits && on_line == v_now[w - 6'd1 - k_now]);
    end
    if (ended && !emitted) assert (dry);
  end
  wire [31:0] v_now = r_now ^ last;
`endif
`endif
