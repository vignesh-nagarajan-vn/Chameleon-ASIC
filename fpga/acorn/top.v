// Chameleon on a SQRL Acorn CLE-215+ (Artix-7 200T), as fpgas.online has it: an M.2 card in a
// Raspberry Pi 5, with its JTAG port and four signal wires on the Pi's header.
// src/chameleon.v goes in as it is. Around it are three things:
//
//   live     The four wires go to any four pins of the chip, and the chip's own SPI port is
//            driven from the JTAG port, one register at a time. So the wires stay free for
//            the protocol, and a real computer is at their other end.
//   replay   A recording of all 24 pins of a simulation (test/, protogen, recordings) is
//            played into the chip. On every clock all 24 output bits are compared with it.
//   counts   Clocks, differences, the first difference.
//
// While a replay waits for more of its recording, the clock of the chip stands still. The chip
// cannot see that, and the comparison is still one of every clock.
//
// With the macro FLASH it is another build (`build.sh synth flash`): the flash memory of the card
// is on four more pins of the chip, behind a guard that lets only commands through that read.
`default_nettype none

module chameleon_acorn #(
    parameter DIV = 40,  // 1200 MHz / DIV
    parameter DEPTH = 15  // 2^DEPTH entries of a recording fit
) (
    input  wire       clk200_p,
    input  wire       clk200_n,
    inout  wire       w0, w1, w2, w3,  // J2 K2 J5 H5, which are GPIO 14, 15, 3 and 4 of the Pi
`ifdef FLASH
    output wire       f_cs, f_mosi, f_wp, f_hold,
    input  wire       f_miso,
`endif
    output wire [3:0] led
);
  // Clocks. `clk` runs always. `cclk` is the same clock, with a gate, for the chip and
  // everything that touches its pins.
  wire clk200, pll_fb, pll_out, locked, clk, cclk;
  reg  run = 1;
  IBUFDS ibuf (.I(clk200_p), .IB(clk200_n), .O(clk200));
  PLLE2_ADV #(
      .CLKFBOUT_MULT(6), .DIVCLK_DIVIDE(1), .CLKIN1_PERIOD(5.0), .CLKOUT0_DIVIDE(DIV), .STARTUP_WAIT("FALSE")
  ) pll (
      .CLKIN1(clk200), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(pll_fb), .CLKFBOUT(pll_fb), .CLKOUT0(pll_out),
      .RST(1'b0), .PWRDWN(1'b0), .LOCKED(locked),
      .DADDR(7'd0), .DCLK(1'b0), .DEN(1'b0), .DI(16'd0), .DWE(1'b0));
  BUFG buf_clk (.I(pll_out), .O(clk));
  // This is a BUFGCE, written out. nextpnr-xilinx 0.8.2 ties IGNORE0 of a BUFGCE to 1, which
  // switches off the part that keeps a pulse from being cut short.
  BUFGCTRL buf_cclk (
      .I0(pll_out), .CE0(run), .S0(1'b1), .IGNORE0(1'b0), .CE1(1'b0), .S1(1'b0), .IGNORE1(1'b1), .I1(), .O(cclk));

  // JTAG. A scan of USER1 is one command of 40 bits, {address, data}, and brings back
  // {address of the last command, what is there}. After the command BULK the next N scans
  // of 72 bits each are entries of a recording.
  wire tck_pin, tck, tdi, capture, shift, update, sel;
  reg  [71:0] sr = 0;
  BSCANE2 #(.JTAG_CHAIN(1)) bscan (
      .TCK(tck_pin), .TDI(tdi), .CAPTURE(capture), .SHIFT(shift), .UPDATE(update), .SEL(sel), .TDO(sr[0]),
      .RESET(), .RUNTEST(), .DRCK(), .TMS());
  BUFG buf_tck (.I(tck_pin), .O(tck));

  reg  [ 6:0] bits = 0;
  reg  [ 7:0] addr = 0;
  reg  [31:0] data = 0, bulk = 0;
  reg         toggle = 0, we = 0;
  reg  [71:0] wdata = 0;
  reg  [DEPTH-1:0] waddr = 0;
  reg  [31:0] rdata;
  localparam BULK = 8'h07, WADDR = 8'h08;
  always @(posedge tck) begin
    we <= 0;
    if (we) waddr <= waddr + 1'b1;
    if (sel && capture) begin
      sr   <= {32'd0, addr, rdata};
      bits <= 0;
    end else if (sel && shift) begin
      if (bulk != 0) sr <= {tdi, sr[71:1]};
      else sr <= {32'd0, tdi, sr[39:1]};
      bits <= bits + 1'b1;
      if (bulk != 0 && bits == 7'd71) begin  // the scan may go on with the next entry
        wdata <= {tdi, sr[71:1]};
        we    <= 1;
        bits  <= 0;
        bulk  <= bulk - 1'b1;
      end
    end else if (sel && update && bits == 7'd40) begin
      bits <= 0;
      addr <= sr[39:32];
      data <= sr[31:0];
      if (sr[39:32] == BULK) bulk <= sr[31:0];
      else if (sr[39:32] == WADDR) waddr <= sr[DEPTH-1:0];
      else toggle <= ~toggle;
    end
  end

  // The recording: {31 bits: for how many clocks, rst_n, uio_in, ui_in, uio_oe, uio_out, uo_out}.
  // Built from block RAMs of 4096 entries of 8 bits, because of two faults of nextpnr-xilinx 0.8.2
  // that the boards showed: the ninth bits (DIP, DOP) come back as 0, and in the mode of 32768
  // entries of 1 bit the lowest address bit does nothing.
  localparam LOW = DEPTH > 12 ? 12 : DEPTH;
  wire [71:0] q;  // always the entry after the current one
  wire [24:0] ahead_next;
  wire [DEPTH-LOW:0] wbank = {1'b0, waddr} >> LOW, rbank = {1'b0, ahead_next[DEPTH-1:0]} >> LOW;
  reg  [DEPTH-LOW:0] bank = 0;
  always @(posedge cclk) bank <= rbank;
  genvar n, bk;
  generate
    for (n = 0; n < 9; n = n + 1) begin : store
      wire [7:0] outs[0:(1<<(DEPTH-LOW))-1];
      for (bk = 0; bk < 1 << (DEPTH - LOW); bk = bk + 1) begin : part
        (* ram_style = "block" *) reg [7:0] mem[0:(1<<LOW)-1];
        reg [7:0] out;
        always @(posedge tck) if (we && wbank == bk) mem[waddr[LOW-1:0]] <= wdata[8*n+:8];
        always @(posedge cclk) out <= mem[ahead_next[LOW-1:0]];
        assign outs[bk] = out;
      end
      assign q[8*n+:8] = outs[bank];
    end
  endgenerate

  // Commands on the free clock: how far the recording is filled, and the gate.
  reg  [2:0] seen = 0;
  reg [31:0] ticks = 0;
  reg [24:0] limit = 0;
  reg        last = 1;
  always @(posedge clk) begin
    seen  <= {seen[1:0], toggle};
    ticks <= ticks + 1'b1;
    if (seen[2] != seen[1] && addr == 8'h01) {last, limit} <= {data[31], data[24:0]};
  end
  reg [24:0] pos = 0, pos_gray = 0, gray1 = 0, gray2 = 0, pos_free = 0;
  integer b;
  always @(posedge clk) begin
    gray1 <= pos_gray;
    gray2 <= gray1;
    for (b = 0; b < 25; b = b + 1) pos_free[b] <= ^(gray2 >> b);
  end
  reg [24:0] left = 0;
  always @(posedge clk) begin
    left <= limit - pos_free;
    run  <= last || (left > 25'd32 && !left[24]);
  end

  // Commands on the gated clock: everything else.
  reg [2:0] cseen = 0;
  wire      go = cseen[2] != cseen[1];
  always @(posedge cclk) cseen <= {cseen[1:0], toggle};

  reg        hold = 1, replay = 0, start = 0;
  reg [19:0] map = 20'hfffff;
  reg [15:0] level = 16'h0080;  // {uio, ui} where no wire goes. ui[7] is CS_N
  reg [15:0] spi_addr = 0;
  reg        flash_on = 0;
  reg  [1:0] tie = 0;  // [0]: uio[2] with uio[6] and uio[3] with uio[7] are one open-drain wire each.
                       // [1]: uio[4] and uio[5] are on them too
  reg        spi_go = 0, spi_read = 0;
  reg [31:0] spi_out = 0;
  always @(posedge cclk) begin
    spi_go <= 0;
    start  <= 0;
    if (go)
      case (addr)
        8'h02: {start, hold} <= data[1:0];
        8'h03: map <= data[19:0];
        8'h04: level <= data[15:0];
        8'h05: spi_addr <= data[15:0];
        8'h06: {spi_go, spi_read, spi_out} <= {2'b10, data};
        8'h09: {spi_go, spi_read} <= 2'b11;
        8'h0a: tie <= data[1:0];
        8'h0b: flash_on <= data[0];
        default: ;
      endcase
  end

  // One frame of the host's SPI port: a word written or read, SCK at a twelfth of the clock.
  reg  [2:0] third = 0;
  reg  [6:0] nbit = 0;
  reg        busy = 0, sck = 0, csn = 1;
  reg [63:0] sout = 0;
  reg [31:0] spi_in = 0;
  reg [1:0]  phase = 0;  // 0 before, 1 bits, 2 after, 3 pause
  reg [3:0]  wait_ = 0;
  wire       miso;
  always @(posedge cclk) begin
    if (spi_go) begin
      busy  <= 1;
      csn   <= 0;
      phase <= 0;
      third <= 0;
      sck   <= 0;
      nbit  <= spi_read ? 7'd64 : 7'd56;
      sout  <= spi_read ? {8'h02, spi_addr, 40'd0} : {8'h01, spi_addr, spi_out, 8'd0};
    end else if (busy) begin
      third <= third == 5 ? 3'd0 : third + 1'b1;
      if (third == 5)
        case (phase)
          0: phase <= 1;
          1: begin
            sck <= ~sck;
            if (!sck) spi_in <= {spi_in[30:0], miso};
            else begin
              sout <= sout << 1;
              nbit <= nbit - 1'b1;
              if (nbit == 1) phase <= 2;
            end
          end
          2: begin
            csn   <= 1;
            phase <= 3;
          end
          3: begin
            wait_ <= wait_ + 1'b1;
            if (wait_[0]) begin
              busy  <= 0;
              wait_ <= 0;
            end
          end
        endcase
    end
  end

  // The four wires. map has 5 bits for each: 0 to 7 is uo, 8 to 15 is uio, 16 to 20 is ui[0..4].
  wire [7:0] uo, uio_out, uio_oe;
  wire [3:0] w_in, w_out, w_oe;
  reg  [7:0] live_uio, live_ui;
  genvar g;
  generate
    for (g = 0; g < 4; g = g + 1) begin : pad
      wire [4:0] m = map[5*g+:5];
      assign w_out[g] = m[3] ? uio_out[m[2:0]] : uo[m[2:0]];
      assign w_oe[g]  = !replay && !m[4] && (!m[3] || uio_oe[m[2:0]]);
    end
  endgenerate
  IOBUF io0 (.IO(w0), .I(w_out[0]), .T(!w_oe[0]), .O(w_in[0]));
  IOBUF io1 (.IO(w1), .I(w_out[1]), .T(!w_oe[1]), .O(w_in[1]));
  IOBUF io2 (.IO(w2), .I(w_out[2]), .T(!w_oe[2]), .O(w_in[2]));
  IOBUF io3 (.IO(w3), .I(w_out[3]), .T(!w_oe[3]), .O(w_in[3]));
  integer i, k;
  always @* begin
    for (i = 0; i < 8; i = i + 1) live_uio[i] = uio_oe[i] ? uio_out[i] : level[8+i];
    live_ui = {level[7:5], level[4:0]};
    for (k = 0; k < 4; k = k + 1)
      for (i = 0; i < 8; i = i + 1) begin
        if (map[5*k+:5] == 5'd8 + i) live_uio[i] = w_in[k];
        if (i < 5 && map[5*k+:5] == 5'd16 + i) live_ui[i] = w_in[k];
      end
    if (tie[0]) begin
      live_uio[3:2] = live_uio[3:2] & live_uio[7:6] & (live_uio[5:4] | {2{!tie[1]}});
      live_uio[7:6] = live_uio[3:2];
      if (tie[1]) live_uio[5:4] = live_uio[3:2];
    end
`ifdef FLASH
    if (flash_on) live_ui[4] = f_miso;
`endif
    live_ui[7:5] = {csn, sck, sout[63]};
  end

  // The flash memory of the card: SCK is uo[4], MOSI uo[5], CS_N uio[4], MISO ui[4]. It holds the
  // image that the card starts with, so nothing may write it. The guard reads the first byte of
  // a transfer along with the memory. If that is not a command that reads, the eighth clock and
  // all after it stay away from the memory, and it ignores a command that is not a whole byte.
  wire [31:0] guard;
`ifdef FLASH
  reg       fs = 0, fd = 0, fc = 1, up = 0, pass = 0;
  reg [3:0] fn = 0;
  reg [7:0] op = 0, stopped = 0;
  wire      f_run = flash_on && uio_oe[4] && !uio_out[4] && !replay;
  wire      rise = uo[4] && !up;
  wire [7:0] op_next = {op[6:0], uo[5]};
  // read ID, read SFDP, read status, read, fast read, read with a longer address
  wire      reads = op_next == 8'h9f || op_next == 8'h5a || op_next == 8'h05 || op_next == 8'h03 || op_next == 8'h0b || op_next == 8'h13;
  wire      pass_next = fn < 7 || (fn == 7 ? reads : pass);
  always @(posedge cclk) begin
    up <= uo[4];
    fc <= !f_run;
    fd <= uo[5];
    fs <= f_run && uo[4] && (rise ? pass_next : pass);
    if (!f_run) begin
      fn   <= 0;
      pass <= 0;
    end else if (rise) begin
      pass <= pass_next;
      if (fn < 8) begin
        op <= op_next;
        fn <= fn + 1'b1;
      end
      if (fn == 7 && !reads) stopped <= stopped + 1'b1;
    end
  end
  assign f_cs = fc;
  assign f_mosi = fd;
  assign f_wp = 1'b1;
  assign f_hold = 1'b1;
  STARTUPE2 startup (  // the clock pin of the memory belongs to the configuration of the FPGA
      .USRCCLKO(fs), .USRCCLKTS(1'b0), .USRDONEO(1'b1), .USRDONETS(1'b0), .CLK(1'b0), .GSR(1'b0), .GTS(1'b0),
      .KEYCLEARB(1'b1), .PACK(1'b0), .PREQ(), .CFGCLK(), .CFGMCLK(), .EOS());
  assign guard = {8'hf1, stopped, op, 7'd0, flash_on};
`else
  assign guard = 32'hffffffff;
`endif

  // The replay.
  reg  [24:0] ahead = 0;
  reg  [30:0] count = 0;
  reg  [15:0] in = 0;
  reg  [23:0] want = 0, want1 = 0, got1 = 0;
  reg         rst = 0, one = 0, check = 0, check1 = 0, done = 0, differ = 0;
  reg  [ 1:0] warm = 0;
  wire        step = replay && one;
  wire        load = step || (warm == 2);
  assign ahead_next = ahead + load;
  always @(posedge cclk) begin
    ahead <= ahead_next;
    pos <= ahead;
    pos_gray <= pos ^ (pos >> 1);
    if (hold && !replay && warm == 0) ahead <= 0;
    if (start) begin
      ahead <= 0;
      warm  <= 1;
      done  <= 0;
    end else if (warm == 1) warm <= 3;
    else if (warm == 3) warm <= 2;
    else if (warm == 2) begin
      warm   <= 0;
      replay <= 1;
    end
    if (load) begin
      {count, rst, in, want} <= q;
      one   <= q[71:41] == 1;
      check <= 1;
    end else begin
      count <= count - 1'b1;
      one   <= count == 2;
    end
    if (step && last && ahead == limit) begin
      replay <= 0;
      check  <= 0;
      rst    <= 0;
      one    <= 0;
      done   <= 1;
    end
    if (go && addr == 8'h02 && !data[1]) begin  // the host stops a replay
      replay <= 0;
      check  <= 0;
      rst    <= 0;
      one    <= 0;
      warm   <= 0;
    end
  end

  // The chip.
  wire [7:0] ui = replay ? in[7:0] : live_ui;
  wire [7:0] uio = replay ? in[15:8] : live_uio;
  (* keep *) reg rst_n = 0;
  always @(posedge cclk) rst_n <= !hold;
  tt_um_vignesh_nagarajan_vn_chameleon chip (
      .ui_in(ui), .uo_out(uo), .uio_in(uio), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(cclk), .rst_n(replay ? rst : rst_n));
  assign miso = uo[7];

  // Every clock of a replay: what the chip drives against what the simulation drove.
  reg [39:0] clocks = 0, clocks1 = 0, first = 0;
  reg [31:0] wrong = 0;
  reg [23:0] first_want = 0, first_got = 0, want2 = 0, got2 = 0;
  reg        check2 = 0;
  always @(posedge cclk) begin
    check1 <= check && replay;
    want1  <= want;
    got1   <= {uio_oe, uio_out, uo};
    check2 <= check1;
    want2  <= want1;
    got2   <= got1;
    differ <= check1 && want1 != got1;
    if (check1) clocks <= clocks + 1'b1;
    clocks1 <= clocks;
    if (differ) begin
      wrong <= wrong + 1'b1;
      if (wrong == 0) begin
        first      <= clocks1;
        first_want <= want2;
        first_got  <= got2;
      end
    end
    if (start) begin
      clocks <= 0;
      wrong  <= 0;
    end
  end

  always @*
    case (addr)
      8'h10: rdata = 32'h43484131;  // "CHA1"
      8'h11: rdata = {DEPTH[7:0], 17'd0, busy, replay, done, run, locked, rst_n, hold};
      8'h12: rdata = spi_in;
      8'h13: rdata = {7'd0, pos_free};
      8'h14: rdata = clocks[31:0];
      8'h15: rdata = {24'd0, clocks[39:32]};
      8'h16: rdata = wrong;
      8'h17: rdata = first[31:0];
      8'h18: rdata = {8'd0, first_want};
      8'h19: rdata = {8'd0, first_got};
      8'h1a: rdata = {uio_oe, live_uio, uo, 4'd0, w_in};
      8'h1b: rdata = ticks;
      8'h1c: rdata = guard;
      default: rdata = 32'hffffffff;
    endcase

  assign led = ~{wrong != 0, replay, !hold, ticks[24]};
endmodule

`default_nettype wire
