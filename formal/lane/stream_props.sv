// The lane on streams of any length, from the spec only: architecture.md section 4
// and isa.md 4.5. The design is the generated chameleon_lane. This file knows its
// ports. The helper invariants that make the induction close look inside the lane;
// they are in stream_help.sv, are proved with the rest, and state nothing new.
//
// lane_props.sv sends 8 bits and looks at them for a bounded time. Here an engine
// sends and takes bits as it likes, for as long as it likes:
//
//   TRIP       loop mode. The engine queues any bits, any number at a time, and does
//              not let the queue run empty before the end. Every data bit comes back
//              once, in order. STUFF_ERR stays 0. After the end the last bits arrive.
//              CODEC, and with STUFFED the stuff kind KIND and any STUFF_N.
//   CRC        with TRIP: the engine may end the stream with `crc emit`, once or more
//              often. Then the bits behind the data are the CRC of the data, each time,
//              for any width, polynomial, init, final XOR and preset. The RX CRC is the
//              CRC of all bits that arrived. MARK: `crc reset` behind the preamble.
//   RXCRC      free line input, NRZ. The RX CRC is the CRC of the bits received.
//
// The reference CRC is the definition by polynomial division, one bit at a time: the
// register R of a CRC of width w is a polynomial of degree below w, and a bit b makes
// it (R * x + b * x^w) mod P. P has the leading x^w that the register form leaves out.
//
// Assumed: the engine sends one command a clock, no more bits than there is room for
// and takes no more than there are (isa.md 4.5: OUT and IN lane stall). It takes bits
// before the buffer is full, since a full buffer drops them. The configuration is
// written once, before the start.

module stream_props (
    input clock,
    input f_push, f_take, f_emit, f_mark,
    input [5:0] f_tx_n, f_rx_n,
    input [31:0] f_tx_data,
    input f_rx_p
);
  reg clear;
  reg cmd_tx_push, cmd_rx_take, cmd_mode_we, cmd_crc_emit, cmd_rx_arm, cfg_we;
  reg [2:0] cmd_crc_reset;
  reg [5:0] cmd_tx_n, cmd_rx_n;
  reg [31:0] cmd_tx_data, cfg_data;
  reg [3:0] cfg_addr;
  wire [7:0] st_status;
  wire [5:0] st_tx_room, st_rx_count;
  wire [31:0] st_rx_data, st_crc;
  wire st_crc_emit_ready, tx_p, tx_n, tx_oe;

  localparam [14:0] TX_EN = 15'h1, RX_EN = 15'h2, CRC_TX = 15'h4, CRC_RX = 15'h8,
      STUFF = 15'h10, SYNCM = 15'h100, LOOP = 15'h200;
`ifdef RXCRC
  localparam [14:0] MODE = RX_EN | CRC_RX;
`else
  localparam [14:0] MODE = TX_EN | RX_EN | LOOP | SYNCM | (`CODEC << 5)
`ifdef STUFFED
      | STUFF
`endif
`ifdef CRC
      | CRC_TX | CRC_RX
`endif
      ;
`endif
  // The preamble, first bit in bit 0, and the pattern that ends it (newest in bit 0).
`ifdef MANCHESTER
  localparam [31:0] SYNCW = (32'hFF << 16) | 32'hAB;
  localparam integer NPRE = 16;
  localparam [15:0] PRE = 16'b1101_0101_0101_0101;
`else
  localparam [31:0] SYNCW = (32'h3 << 16) | 32'h2;
  localparam integer NPRE = 1;
  localparam [15:0] PRE = 16'h0;
`endif

  // ------------------------------------------------------------ free constants
  (* anyconst *) reg [23:0] LDIV;           // 16.8 clocks per bit, below 2.0 acts as 2.0
  (* anyconst *) reg [7:0] FREE_IDLE;
`ifdef RXCRC
  wire [7:0] IDLE_BITS = FREE_IDLE;
`else
  wire [7:0] IDLE_BITS = 8'd0;              // so every edge resyncs (architecture.md 4.5)
`endif
  wire [23:0] period = LDIV < 24'h200 ? 24'h200 : LDIV;
  (* anyconst *) reg [31:0] POLY, INIT, XOROUT;
  (* anyconst *) reg [4:0] WIDTH;       // 0 means 32
  (* anyconst *) reg [2:0] SN;
  (* anyconst *) reg PRESET;
  wire [5:0] w = WIDTH == 0 ? 6'd32 : {1'b0, WIDTH};
  wire [31:0] used = 32'hFFFF_FFFF << (6'd32 - w);
`ifdef STUFFED
  wire [1:0] KINDBITS = `KIND;
  wire [2:0] STUFFBITS = SN;
`else
  wire [1:0] KINDBITS = 2'd0;
  wire [2:0] STUFFBITS = 3'd0;
`endif
  always @(*) begin
    assume ((POLY & ~used) == 0 && (INIT & ~used) == 0 && (XOROUT & ~used) == 0);
    assume (SN != 3'd0);
`ifdef STUFFED
    if (`KIND >= 2) assume (SN >= 3'd2);    // V-41
`endif
  end

  // ------------------------------------------------------------ commands
  reg init = 1'b1;
  always @(posedge clock) init <= 1'b0;
  always @(*) clear = init;
  reg [3:0] t = 0;                          // clocks since reset, up to 10
  always @(posedge clock) if (!init && t != 4'd10) t <= t + 1'b1;
  wire run = !init && t == 4'd10;

  reg begun = 0, ended = 0;                 // the first push; no push may follow
  wire dry = begun && st_tx_room == 6'd32;
  always @(posedge clock) begin
    if (init) begun <= 0;
    else if (cmd_tx_push) begun <= 1;
    if (init) ended <= 0;
    else if (dry || cmd_crc_emit) ended <= 1;
  end

  always @(*) begin
    cmd_tx_push = 0; cmd_tx_n = f_tx_n; cmd_tx_data = f_tx_data;
    cmd_rx_take = 0; cmd_rx_n = f_rx_n; cmd_mode_we = 0;
    cmd_crc_reset = 0; cmd_crc_emit = 0; cmd_rx_arm = 0;
    cfg_we = 0; cfg_addr = 0; cfg_data = 0;
    if (!init) case (t)
      4'd0: begin cfg_we = 1; cfg_addr = 0; cfg_data = LDIV; end
      4'd1: begin cfg_we = 1; cfg_addr = 5; cfg_data = {8'd0, IDLE_BITS, 2'd0, KINDBITS, 1'b0, STUFFBITS, 3'd0, WIDTH}; end
      4'd2: begin cfg_we = 1; cfg_addr = 12; cfg_data = WIDTH; end
      4'd3: begin cfg_we = 1; cfg_addr = 6; cfg_data = SYNCW; end
      4'd4: begin cfg_we = 1; cfg_addr = PRESET ? 4'd8 : 4'd1; cfg_data = POLY; end
      4'd5: begin cfg_we = 1; cfg_addr = PRESET ? 4'd9 : 4'd2; cfg_data = INIT; end
      4'd6: begin cfg_we = 1; cfg_addr = PRESET ? 4'd10 : 4'd3; cfg_data = XOROUT; end
      4'd7: cmd_mode_we = 1;
      4'd8: cmd_crc_reset = {PRESET, 2'b11};
      4'd9: cmd_rx_arm = 1;
      default: begin
        cmd_tx_push = f_push; cmd_rx_take = f_take; cmd_crc_emit = f_emit;
        if (f_mark) cmd_crc_reset = {PRESET, 2'b01};
      end
    endcase
  end

  reg was_ready = 0;
  always @(posedge clock) was_ready <= st_crc_emit_ready;
  reg marked = 0;
  always @(posedge clock) marked <= !init && (marked || (run && f_mark));
  always @(*) if (run) begin
    assume (f_push + f_take + f_emit + f_mark <= 1);
`ifdef RXCRC
    assume (!f_push && !f_emit && !f_mark);
`else
    if (f_push) begin
      assume (f_tx_n >= 1 && f_tx_n <= 32 && f_tx_n <= st_tx_room);
      assume (!dry && !ended);
      // The first push has the preamble. In front of an Ethernet frame it is all of it,
      // and `crc reset` marks the first bit of the data, as programs/ethernet_tx does.
      if (!begun) assume (f_tx_n >= NPRE && f_tx_data[NPRE-1:0] == PRE[NPRE-1:0]);
`ifdef MARK
      if (!begun) assume (f_tx_n == NPRE); else assume (marked);
`endif
    end
`ifdef MARK
    if (f_mark) assume (begun && !marked);
    if (f_emit) assume (marked && (emitted || nrest != 0));
`else
    assume (!f_mark);
`endif
`ifdef CRC
    // More `crc emit`s may follow the first, each as soon as the lane is ready for it, so
    // that the line does not go idle. They send the same CRC again (architecture.md 4.5).
    if (f_emit) assume (begun && st_crc_emit_ready && (emitted ? !was_ready : !dry));
`else
    assume (!f_emit);
`endif
`endif
    if (f_take) assume (f_rx_n >= 1 && f_rx_n <= st_rx_count);
    if (st_rx_count >= 6'd30) assume (f_take);
  end

  // ------------------------------------------------------------ the lane
`ifdef HELP
  wire [14:0] R_mode;
  wire [1:0] R_line;
  wire [23:0] R_ldiv, R_ctrl, R_acc, R_ph;
  wire [5:0] R_ctrl_b, R_qcnt, R_emit_pos, R_bcnt;
  wire [31:0] R_sync, R_poly_a, R_poly_b, R_init_a, R_init_b, R_xorout_a, R_xorout_b, R_q,
      R_ql0, R_ql1, R_qs, R_qf, R_qfp, R_crc_tx, R_crc_rx, R_buf;
  wire R_half, R_sec_p, R_stuff_pend, R_run_last, R_nrzi, R_feed_on, R_emit_pend,
      R_emit_stuff, R_emitting, R_rst_next, R_rst_preset, R_tx_sel, R_out_p, R_prev,
      R_nrzi_prev, R_mh_have, R_mh_first, R_armed, R_synced, R_dlast, R_stuff_err,
      R_rx_sel;
  wire [3:0] R_run_cnt, R_dcnt;
  wire [4:0] R_emit_left, R_emit_idx;
  wire [15:0] R_sr, R_sr_valid;
`endif
  chameleon_lane dut (
`ifdef HELP
      .R_mode(R_mode), .R_line(R_line), .R_ldiv(R_ldiv), .R_ctrl(R_ctrl),
      .R_ctrl_b(R_ctrl_b), .R_sync(R_sync), .R_poly_a(R_poly_a), .R_poly_b(R_poly_b),
      .R_init_a(R_init_a), .R_init_b(R_init_b), .R_xorout_a(R_xorout_a),
      .R_xorout_b(R_xorout_b), .R_q(R_q), .R_ql0(R_ql0), .R_ql1(R_ql1), .R_qs(R_qs),
      .R_qf(R_qf), .R_qfp(R_qfp), .R_qcnt(R_qcnt), .R_acc(R_acc), .R_half(R_half),
      .R_sec_p(R_sec_p), .R_stuff_pend(R_stuff_pend), .R_run_last(R_run_last),
      .R_run_cnt(R_run_cnt), .R_nrzi(R_nrzi), .R_crc_tx(R_crc_tx), .R_feed_on(R_feed_on),
      .R_emit_pend(R_emit_pend), .R_emit_pos(R_emit_pos), .R_emit_stuff(R_emit_stuff),
      .R_emitting(R_emitting), .R_emit_left(R_emit_left), .R_emit_idx(R_emit_idx),
      .R_rst_next(R_rst_next), .R_rst_preset(R_rst_preset), .R_tx_sel(R_tx_sel),
      .R_out_p(R_out_p), .R_prev(R_prev), .R_ph(R_ph), .R_nrzi_prev(R_nrzi_prev),
      .R_mh_have(R_mh_have), .R_mh_first(R_mh_first), .R_sr(R_sr), .R_sr_valid(R_sr_valid),
      .R_armed(R_armed), .R_synced(R_synced), .R_dlast(R_dlast), .R_dcnt(R_dcnt),
      .R_stuff_err(R_stuff_err), .R_crc_rx(R_crc_rx), .R_rx_sel(R_rx_sel), .R_buf(R_buf),
      .R_bcnt(R_bcnt),
`endif
      .clock(clock), .clear(clear), .cmd_lane(1'b0),
      .cmd_tx_push(cmd_tx_push), .cmd_tx_n(cmd_tx_n), .cmd_tx_data(cmd_tx_data),
      .cmd_rx_take(cmd_rx_take), .cmd_rx_n(cmd_rx_n),
      .cmd_mode_we(cmd_mode_we), .cmd_mode(MODE),
      .cmd_crc_reset(cmd_crc_reset), .cmd_crc_emit(cmd_crc_emit),
      .cmd_line_we(1'b0), .cmd_line(2'd0), .cmd_rx_arm(cmd_rx_arm),
      .cfg_we(cfg_we), .cfg_addr(cfg_addr), .cfg_data(cfg_data),
      .rx_p(f_rx_p), .rx_n(1'b0),
      .st_status(st_status), .st_tx_room(st_tx_room), .st_rx_count(st_rx_count),
      .st_rx_data(st_rx_data), .st_crc(st_crc), .st_crc_emit_ready(st_crc_emit_ready),
      .tx_p(tx_p), .tx_n(tx_n), .tx_oe(tx_oe));

  // ------------------------------------------------------------ what comes out
  // A bit has arrived if the count is not what the last clock's take left.
  reg [5:0] left = 0;
  always @(posedge clock)
    left <= init ? 6'd0 : st_rx_count - (cmd_rx_take ? cmd_rx_n : 6'd0);
  wire arrived = !init && st_rx_count != left;
  wire bit_in = st_rx_data[st_rx_count - 6'd1];
  always @(*) if (!init) assert (st_rx_count == left || st_rx_count == left + 6'd1);

  // One step of the division, on polynomials with the constant term in bit 0.
  function [31:0] step(input [31:0] r, input b);
    reg [32:0] rx, p;
    begin
      rx = {r, 1'b0} ^ ({32'd0, b} << w);                         // R x + b x^w
      p = {1'b0, POLY >> (6'd32 - w)} | (33'd1 << w);             // P
      step = rx[w] ? rx ^ p : rx;
    end
  endfunction
  wire [31:0] first = INIT >> (6'd32 - w), last = XOROUT >> (6'd32 - w);

`ifdef CRC
`define RX_REFERENCE
`endif
`ifdef RXCRC
`define RX_REFERENCE
`endif
`ifdef RX_REFERENCE
  reg [31:0] rx;                            // the CRC of every bit but the newest
  wire [31:0] rx_now = arrived ? step(rx, bit_in) : rx;
  always @(posedge clock) rx <= init || t <= 4'd8 ? first : rx_now;
  always @(*) if (run) assert (st_crc == (rx_now ^ last));    // IN crc: right-aligned
`endif

`ifndef RXCRC
  // The data bits that have not arrived, the oldest in bit 0.
  reg [47:0] sent = 0;
  reg [5:0] n = 0;
  wire [5:0] skip = begun ? 6'd0 : NPRE;
  wire [47:0] rest = arrived && n != 0 ? sent >> 1 : sent;
  wire [5:0] nrest = arrived && n != 0 ? n - 6'd1 : n;
  always @(posedge clock)
    if (init) begin
      sent <= 0; n <= 0;
    end else if (cmd_tx_push) begin
      sent <= (rest & ((48'd1 << nrest) - 48'd1)) | ({16'd0, cmd_tx_data >> skip} << nrest);
      n <= nrest + cmd_tx_n - skip;
    end else begin
      sent <= rest; n <= nrest;
    end
  always @(*) if (run) begin
    assert (n <= 6'd40);                    // so `sent` never loses one
    if (arrived && n != 0) assert (bit_in == sent[0]);
    if (n != 0) assert (!st_status[6]);
    if (!begun) assert (!arrived);
  end
`ifdef CRC
  reg [6:0] owed = 0;                       // CRC bits that have not arrived
  reg emitted = 0;
  wire of_crc = n == 0 && owed != 0;
`else
  wire of_crc = 0;
`endif
  // Nothing is sent but the bits of the engine: a bit that comes when none is left is a
  // sample of the idle line. It is taken one clock before the bit is in the buffer, and
  // TX_IDLE says then that the lane has finished.
  wire more = n != 0 || of_crc;
  reg was_idle = 0;
  always @(posedge clock) was_idle <= dry && st_status[0];
  always @(*) if (run && arrived && !more) assert (was_idle);
  // The lane never stands still. While a bit is queued or outstanding, one leaves the
  // queue or arrives within two symbols and two clocks, or three symbols with stuffing.
  // Each event uses up one bit, so in the end every bit arrives.
`ifdef MANCHESTER
  wire [24:0] symbol = {period, 1'b0};
`else
  wire [24:0] symbol = period;
`endif
  localparam integer EXTRA = (MODE & STUFF) ? 1 : 0;
  reg [19:0] gap = 0;                       // clocks since the last such event
  reg [5:0] room = 0;                       // what TX_ROOM is if no bit has left
  wire event_now = arrived || st_tx_room != room;
  wire [28:0] limit = symbol * (2 + EXTRA) + 29'd512;
  always @(posedge clock) begin
    room <= init ? 6'd32 : st_tx_room - (cmd_tx_push ? cmd_tx_n : 6'd0);
    gap <= init || !begun ? 20'd0 : event_now ? 20'd1 : &gap ? gap : gap + 1'b1;
  end
  always @(*) if (run && begun && (more || !dry)) assert ({gap, 8'd0} < limit);

`ifdef CRC
  // The CRC of the data that arrived, and of the preamble if no `crc reset` followed it.
  reg [31:0] r;
`ifdef MARK
  wire [31:0] start = first;
`else
  wire [31:0] start = step(first, PRE[0]);  // NRZ and NRZI: a preamble of one bit
`endif
  always @(posedge clock) begin
    if (init || t <= 4'd8) begin
      r <= start; owed <= 0; emitted <= 0;
    end else begin
      if (arrived && n != 0) r <= step(r, bit_in);
      owed <= owed - (arrived && of_crc) + (cmd_crc_emit ? w : 7'd0);
      if (cmd_crc_emit) emitted <= 1;
    end
  end
  wire [31:0] v = r ^ last;
  // From bit w - 1 down. The end of one CRC and the next one can both be outstanding.
  wire [4:0] next_bit = owed > w ? owed - w - 7'd1 : owed - 7'd1;
  always @(*) if (run && arrived && of_crc) assert (bit_in == v[next_bit]);
`endif
`endif

  // Something has to happen: a proof about an engine that never sends says nothing.
  reg [6:0] total = 0;                      // bits that arrived
  always @(posedge clock) if (!init && arrived && total != 7'h7F) total <= total + 1'b1;
`ifdef FIXED
  // For the tasks that look for a trace from reset (cover and bug): one setting, so that
  // they are quick. They need no more than that, since they only show that a trace exists.
  reg fed = 0;                              // data has been queued behind the preamble
  always @(posedge clock) if (begun && cmd_tx_push) fed <= 1;
  always @(*) begin
    assume (LDIV == `FIXED && SN == 3'd2 && PRESET);
    assume (WIDTH == `FIXED_W && INIT == used && XOROUT == used);
    assume (POLY == (`FIXED_W == 0 ? 32'h04C1_1DB7 : 32'h2800_0000));    // CRC-32, USB CRC5
`ifdef MANCHESTER
    // 16 preamble bits take 64 clocks, so the engine does as good as one thing.
    if (run) assume (f_take == (st_rx_count >= 6'd8) && f_rx_n == 6'd8);
`ifdef MARK
    if (run) assume (f_push == (!begun || (marked && !fed)));
    if (run && begun) assume (f_mark == !marked && f_tx_n == 6'd6);
`else
    if (run) assume (f_push == !begun && f_tx_n == 6'd25);
`endif
`endif
  end
`endif
  always @(posedge clock) if (run) begin
    cover (total == 7'd8);
`ifndef RXCRC
    cover (dry && n == 0 && total >= 7'd6 && st_status[0]);
`endif
`ifdef CRC
    cover (emitted && owed == 0 && dry);
    cover (owed > w);                       // a second CRC right behind the first
`endif
  end

`ifdef HELP
`include "stream_help.sv"
`endif
endmodule
