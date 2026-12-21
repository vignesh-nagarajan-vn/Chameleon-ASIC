// Formal properties of one lane (PLAN section 7.2), from the spec only:
// architecture.md section 4 and isa.md 4.5. The design is the generated
// chameleon_lane; only its ports are known (ai-log, notes on independence).
//
// One wrapper, several checks, picked by a define from lane.sby:
//
//   STATUS     status bits against the counts, counts in range, SE0 from
//              the inputs of the same clock, SYNC only after rx arm, idle
//              line while tx_en is 0. Free commands, as an engine sends
//              them (one per clock, never more than room or count).
//   RT_NRZI    loop mode, NRZI: 8 free data bits arrive as sent.
//   RT_STUFF   loop mode, NRZ, stuffing with a free STUFF_N and the kind
//              given by KIND: the destuffed bits equal the sent bits and
//              STUFF_ERR stays 0 (stuffing then destuffing is the identity).
//   RT_MAN     loop mode, Manchester codec CODEC after a preamble: the
//              data arrives as sent.
//   CRC_RX     free line input, NRZ: the RX CRC equals a reference CRC fed
//              with the received bits, for a free polynomial and init.
//   PRESET_B   with CRC_RX or CRC_TX: the parameters go to preset B
//              (config words 8 to 12) and both resets select B, while
//              preset A keeps its reset values (isa.md 4.5, v1.4).
//   EMIT2      with CRC_TX: after the first CRC has arrived the RX is
//              armed again and a second emit follows with no TX reset
//              between; it sends the same CRC again (B-02, V-42).
//   CRC_TX     loop mode: the CRC the lane emits after 8 free data bits
//              equals a reference CRC of WIDTH bits over them.
//
// Each round trip sends a sync bit 0 after the idle line (1), and the RX
// waits for the sync pattern "1 then 0" (newest bit 0), so the first data
// bit is the first stored bit (architecture.md 4.5, Sync).

module lane_props (
    input clock,
    // Free inputs, used by the STATUS check.
    input f_push, f_take, f_mode_we, f_emit, f_line_we, f_arm,
    input [2:0] f_crc_reset,
    input [5:0] f_tx_n, f_rx_n,
    input [31:0] f_tx_data,
    input [14:0] f_mode,
    input [1:0] f_line,
    input f_cfg_we,
    input [3:0] f_cfg_addr,
    input [31:0] f_cfg_data,
    input f_rx_p, f_rx_n_line
);
  // ------------------------------------------------------------ the lane
  reg clear;
  reg cmd_tx_push, cmd_rx_take, cmd_mode_we, cmd_crc_emit, cmd_line_we,
      cmd_rx_arm, cfg_we;
  reg [2:0] cmd_crc_reset;
  reg [1:0] cmd_line;
  reg [5:0] cmd_tx_n, cmd_rx_n;
  reg [31:0] cmd_tx_data, cfg_data;
  reg [14:0] cmd_mode;
  reg [3:0] cfg_addr;
  reg rx_p, rx_n;
  wire [7:0] st_status;
  wire [5:0] st_tx_room, st_rx_count;
  wire [31:0] st_rx_data, st_crc;
  wire st_crc_emit_ready, tx_p, tx_n, tx_oe;

  chameleon_lane dut (
      .clock(clock), .clear(clear), .cmd_lane(1'b0),
      .cmd_tx_push(cmd_tx_push), .cmd_tx_n(cmd_tx_n),
      .cmd_tx_data(cmd_tx_data), .cmd_rx_take(cmd_rx_take),
      .cmd_rx_n(cmd_rx_n), .cmd_mode_we(cmd_mode_we), .cmd_mode(cmd_mode),
      .cmd_crc_reset(cmd_crc_reset), .cmd_crc_emit(cmd_crc_emit),
      .cmd_line_we(cmd_line_we), .cmd_line(cmd_line),
      .cmd_rx_arm(cmd_rx_arm), .cfg_we(cfg_we), .cfg_addr(cfg_addr),
      .cfg_data(cfg_data), .rx_p(rx_p), .rx_n(rx_n),
      .st_status(st_status), .st_tx_room(st_tx_room),
      .st_rx_count(st_rx_count), .st_rx_data(st_rx_data), .st_crc(st_crc),
      .st_crc_emit_ready(st_crc_emit_ready),
      .tx_p(tx_p), .tx_n(tx_n), .tx_oe(tx_oe));

  // Reset in the first clock: flops do not power up at 0.
  reg init = 1'b1;
  always @(posedge clock) init <= 1'b0;
  always @(*) clear = init;

  // Clocks since reset, saturating.
  reg [7:0] t = 0;
  always @(posedge clock) if (!init && t != 8'hFF) t <= t + 1'b1;

  localparam [14:0] TX_EN = 15'h1, RX_EN = 15'h2, CRC_TX = 15'h4,
      CRC_RX = 15'h8, STUFF = 15'h10, DIFF = 15'h80, SYNCM = 15'h100,
      LOOP = 15'h200;

`ifdef STATUS
  // ------------------------------------------------------------ STATUS
  // The engine side's rules (isa.md 4.5): one lane command per clock; OUT
  // lane waits for room, IN lane for bits; crc emit waits for ready.
  wire [2:0] ncmd = f_push + f_take + f_mode_we + f_emit + f_line_we + f_arm
                    + (f_crc_reset != 3'd0);
  always @(*) begin
    cmd_tx_push = f_push; cmd_tx_n = f_tx_n; cmd_tx_data = f_tx_data;
    cmd_rx_take = f_take; cmd_rx_n = f_rx_n;
    cmd_mode_we = f_mode_we; cmd_mode = f_mode;
    cmd_crc_reset = f_crc_reset; cmd_crc_emit = f_emit;
    cmd_line_we = f_line_we; cmd_line = f_line; cmd_rx_arm = f_arm;
    cfg_we = f_cfg_we; cfg_addr = f_cfg_addr; cfg_data = f_cfg_data;
    rx_p = f_rx_p; rx_n = f_rx_n_line;
    if (!init) begin
      assume (ncmd <= 3'd1);
      if (f_push) assume (f_tx_n >= 6'd1 && f_tx_n <= 6'd32
                          && f_tx_n <= st_tx_room);
      if (f_take) assume (f_rx_n >= 6'd1 && f_rx_n <= st_rx_count);
      if (f_emit) assume (st_crc_emit_ready);
      assume (f_mode[14:12] == 3'd0);
    end
  end

  // The MODE the lane holds: a write acts at the end of its clock.
  reg [14:0] mode = 0;
  reg armed = 0;
  always @(posedge clock) begin
    if (init) begin
      mode <= 0;
      armed <= 0;
    end else begin
      if (f_mode_we) mode <= f_mode;
      if (f_arm) armed <= 1'b1;
    end
  end
  reg [14:0] mode_q = 0;           // MODE one clock ago
  always @(posedge clock) mode_q <= init ? 15'd0 : mode;

  wire raw_p = (mode & LOOP) ? tx_p : rx_p;
  wire raw_n = (mode & LOOP) ? tx_n : rx_n;

  always @(*) begin
    if (!init) begin
      // 4.3: TX_READY is room for 8 bits, RX_AVAIL at least 8 bits.
      assert (st_status[1] == (st_tx_room >= 6'd8));
      assert (st_status[2] == (st_rx_count >= 6'd8));
      // 4.5: 32-bit queue and buffer.
      assert (st_tx_room <= 6'd32);
      assert (st_rx_count <= 6'd32);
      // 4.5, Input: SE0 is diff and both raw lines low (V-34: this clock).
      assert (st_status[4] == ((mode & DIFF) != 0 && !raw_p && !raw_n));
      // 4.3: SYNC means a match since rx arm, so never before one.
      if (!armed) assert (!st_status[3]);
      // 4.5, oe: 0 while tx_en is 0 (the registers load every clock).
      if (!(mode & TX_EN) && !(mode_q & TX_EN) && t > 1) assert (!tx_oe);
    end
  end

  always @(posedge clock) begin
    if (!init) begin
      cover (st_status[3]);
      cover (st_status[2]);
      cover (tx_oe);
      cover (st_status[7]);
    end
  end
`else
  // ------------------------------------------------------- driven checks
  // Free constants: data bits, CRC parameters, STUFF_N.
  (* anyconst *) reg [7:0] D;
  (* anyconst *) reg [31:0] POLY, INIT, XOROUT;
  (* anyconst *) reg [2:0] SN;

`ifdef RT_MAN
  // Manchester: LDIV is the half-bit period. Preamble 1010 1010, then the
  // delimiter 1010 1011 that the 8-bit sync pattern 0xAB matches (newest
  // bit is pattern bit 0), as a Manchester decoder aligns within a few
  // bits of any preamble (4.5, Decoders).
  localparam [14:0] MODE = TX_EN | RX_EN | LOOP | SYNCM | (`CODEC << 5);
  localparam [31:0] SYNCW = (32'hFF << 16) | 32'hAB;
  localparam [5:0] NPRE = 6'd16;
  localparam [15:0] PRE = 16'b1101_0101_0101_0101;   // LSB first on the line
`else
  localparam [31:0] SYNCW = (32'h3 << 16) | 32'h2;
  localparam [5:0] NPRE = 6'd1;
  localparam [15:0] PRE = 16'h0;                      // the sync bit 0
`ifdef RT_NRZI
  localparam [14:0] MODE = TX_EN | RX_EN | LOOP | SYNCM | (15'd1 << 5);
`elsif RT_STUFF
  localparam [14:0] MODE = TX_EN | RX_EN | LOOP | SYNCM | STUFF;
`elsif CRC_TX
  localparam [14:0] MODE = TX_EN | RX_EN | LOOP | SYNCM | CRC_TX;
`elsif CRC_RX
  localparam [14:0] MODE = RX_EN | CRC_RX;
`endif
`endif

`ifdef CRC_TX
  localparam integer W = `WIDTH;
`else
  localparam integer W = 32;
`endif
`ifdef PRESET_B
  localparam [3:0] PB = 4'd1;
`else
  localparam [3:0] PB = 4'd0;
`endif
  reg rearmed = 1'b0, emitted2 = 1'b0;
`ifdef EMIT2
  always @(posedge clock) begin
    if (init) begin
      rearmed <= 1'b0;
      emitted2 <= 1'b0;
    end else begin
      if (cmd_rx_arm && t > 8'd12) rearmed <= 1'b1;
      if (rearmed && cmd_crc_emit) emitted2 <= 1'b1;
    end
  end
`endif
  wire [31:0] WMASK = 32'hFFFF_FFFF << (32 - W);

  // CRC parameters are written left-aligned to the width (4.5, Bit order).
  always @(*) begin
    assume ((POLY & ~WMASK) == 0 && (INIT & ~WMASK) == 0
            && (XOROUT & ~WMASK) == 0);
    assume (SN != 3'd0);
`ifdef RT_STUFF
    // V-41: with STUFF_N 1 and kind "identical" the TX does not stuff
    // after its own stuff bit but the destuffer expects it, so the round
    // trip is not the identity there (model and RTL agree).
    if (`KIND >= 2) assume (SN >= 3'd2);
`endif
  end

`ifdef CRC_RX
  // An input that changes every clock hard-syncs the DPLL in every clock
  // (IDLE_BITS 0), so no bit is sampled. Hold each level two clocks.
  reg p_q = 1'b1, chg_q = 1'b0;
  always @(posedge clock) begin
    p_q <= f_rx_p;
    chg_q <= !init && f_rx_p != p_q;
  end
  always @(*) if (!init && chg_q) assume (f_rx_p == p_q);
`endif

  // The command schedule, one per clock after reset.
  always @(*) begin
    cmd_tx_push = 0; cmd_tx_n = 0; cmd_tx_data = 0;
    cmd_rx_take = 0; cmd_rx_n = 0; cmd_mode_we = 0; cmd_mode = 0;
    cmd_crc_reset = 0; cmd_crc_emit = 0; cmd_line_we = 0; cmd_line = 0;
    cmd_rx_arm = 0; cfg_we = 0; cfg_addr = 0; cfg_data = 0;
    rx_p = f_rx_p; rx_n = 0;
    if (!init) case (t)
      8'd0: begin cfg_we = 1; cfg_addr = 0; cfg_data = 32'h200; end
      8'd1: begin cfg_we = 1; cfg_addr = 5 + PB * 7; cfg_data = W[4:0]
`ifdef RT_STUFF
                  | (SN << 8) | (`KIND << 12)
`endif
                  ; end
      8'd2: begin cfg_we = 1; cfg_addr = 6; cfg_data = SYNCW; end
      8'd3: begin cfg_we = 1; cfg_addr = 1 + PB * 7; cfg_data = POLY; end
      8'd4: begin cfg_we = 1; cfg_addr = 2 + PB * 7; cfg_data = INIT; end
      8'd5: begin cfg_we = 1; cfg_addr = 3 + PB * 7; cfg_data = XOROUT; end
      8'd6: begin cmd_mode_we = 1; cmd_mode = MODE; end
      8'd7: cmd_crc_reset = {PB[0], 2'b10};   // RX CRC = INIT, before arm
      8'd8: cmd_rx_arm = 1;
      8'd9: begin cmd_tx_push = 1; cmd_tx_n = NPRE; cmd_tx_data = PRE; end
      8'd10: cmd_crc_reset = {PB[0], 2'b01};  // TX CRC starts with D
      8'd11: begin cmd_tx_push = 1; cmd_tx_n = 8; cmd_tx_data = D; end
`ifdef CRC_TX
      8'd12: cmd_crc_emit = 1;
`endif
      default: ;
    endcase
`ifdef EMIT2
    if (!init && t > 8'd12 && !rearmed && st_rx_count >= 8 + W)
      cmd_rx_arm = 1;
    if (!init && rearmed && !emitted2) cmd_crc_emit = 1;
`endif
  end

  // Reference CRC (4.5, Bit order): fb = reg[31] ^ bit,
  // reg = (reg << 1) ^ (fb ? POLY : 0).
  function [31:0] crc_feed(input [31:0] r, input b);
    crc_feed = (r << 1) ^ ((r[31] ^ b) ? POLY : 32'd0);
  endfunction

`ifdef CRC_RX
  // Feed the reference with each bit as it appears in the RX buffer.
  reg [31:0] ref_crc;
  reg [5:0] seen;
  always @(posedge clock) begin
    if (init || t < 8'd8) begin
      ref_crc <= INIT;
      seen <= 0;
    end else if (st_rx_count > seen) begin
      ref_crc <= crc_feed(ref_crc, st_rx_data[seen]);
      seen <= seen + 1'b1;
    end
  end
  always @(*) begin
    if (!init && t > 8'd8 && st_rx_count == seen)
      assert (st_crc == (ref_crc ^ XOROUT));   // 4.5, IN crc: width 32
  end
  always @(*) if (!init && t == `TEND) assert (st_rx_count >= 6'd10);   // one bit per 3 clocks at worst
`else
  // Round trips: the received bits are the sent ones.
  integer i;
  always @(*) begin
    if (!init && !rearmed) begin
      for (i = 0; i < 8; i = i + 1)
        if (st_rx_count > i) assert (st_rx_data[i] == D[i]);
`ifdef RT_STUFF
      // The idle line after the packet may reach the destuffer (the spec
      // ends no packet), so the check covers the data bits only.
      if (st_rx_count < 6'd8) assert (!st_status[6]);
`endif
    end
  end

`ifdef CRC_TX
  // The emitted CRC follows D: v = reg ^ XOROUT, sent from bit 31 down.
  reg [31:0] r;
  integer k;
  always @(*) begin
    r = INIT;
    for (k = 0; k < 8; k = k + 1) r = crc_feed(r, D[k]);
    r = r ^ XOROUT;
    if (!init && !rearmed)
      for (k = 0; k < W; k = k + 1)
        if (st_rx_count > 8 + k) assert (st_rx_data[8 + k] == r[31 - k]);
`ifdef EMIT2
    // B-02 (V-42): the TX CRC is not fed after an emit (architecture.md
    // 4.5), so the second emit sends the same CRC. Its first bit, a 0,
    // is the sync pattern; the rest arrives as data.
    assume (!r[31]);
    if (!init && rearmed)
      for (k = 0; k < W - 1; k = k + 1)
        if (st_rx_count > k) assert (st_rx_data[k] == r[30 - k]);
`endif
  end
  // All of it arrives within the bound (TEND set by lane.sby).
`ifdef EMIT2
  always @(*) if (!init && t == `TEND) assert (rearmed && st_rx_count >= W - 1);
`else
  always @(*) if (!init && t == `TEND) assert (st_rx_count >= 8 + W);
`endif
`else
  always @(*) if (!init && t == `TEND) assert (st_rx_count >= 6'd8);
`endif
`endif
`endif
endmodule
