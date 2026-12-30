// Chameleon on a Digilent Arty A7-35T (Artix-7 35T), whose Ethernet PHY is a TI DP83848J.
// src/chameleon.v goes in as it is. Between the chip and the PHY there are only wires. This file
// also makes the 25 MHz reference clock that the PHY needs, and its reset.
//
//   chip       PHY               chip       PHY
//   ui[0]      RX_CLK            uo[0..3]   TXD0..3
//   ui[1..4]   RXD0..3           uo[4]      TX_EN
//   uio[0]     RX_DV             uo[5]      MDC
//   uio[1]     TX_CLK            uio[2]     MDIO
//
// The chip's own SPI port is driven from the JTAG port, one register at a time. That part comes
// from fpga/acorn/top.v. The watcher at the end reads the same wires and drives none of them:
// it counts frames and keeps a recording, because nobody can put a scope on a borrowed board.
//
// COL goes only to the watcher. It is here for its pull-up (arty.xdc).
`default_nettype none

module chameleon_arty #(
    parameter DIV = 20,  // 1200 MHz / DIV
    parameter DEPTH = 13  // 2^DEPTH samples in the recording of the watcher
) (
    input  wire       clk100,
    output wire       eth_ref_clk, eth_rstn, eth_mdc, eth_tx_en,
    output wire [3:0] eth_txd,
    inout  wire       eth_mdio,
    input  wire       eth_rx_clk, eth_rx_dv, eth_rxerr, eth_tx_clk, eth_col,
    input  wire [3:0] eth_rxd,
    output wire [3:0] led
);
  wire pll_fb, pll_out, pll_25, locked, clk;
  PLLE2_ADV #(
      .CLKFBOUT_MULT(12), .DIVCLK_DIVIDE(1), .CLKIN1_PERIOD(10.0), .CLKOUT0_DIVIDE(DIV), .CLKOUT1_DIVIDE(48),
      .STARTUP_WAIT("FALSE")
  ) pll (
      .CLKIN1(clk100), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(pll_fb), .CLKFBOUT(pll_fb), .CLKOUT0(pll_out),
      .CLKOUT1(pll_25), .RST(1'b0), .PWRDWN(1'b0), .LOCKED(locked),
      .DADDR(7'd0), .DCLK(1'b0), .DEN(1'b0), .DI(16'd0), .DWE(1'b0));
  BUFG buf_clk (.I(pll_out), .O(clk));
  BUFG buf_25 (.I(pll_25), .O(eth_ref_clk));

  // JTAG. A scan of USER1 is one command of 40 bits, {address, data}, and brings back
  // {address of the last command, what is there}.
  wire tck_pin, tck, tdi, capture, shift, update, sel;
  reg  [39:0] sr = 0;
  BSCANE2 #(.JTAG_CHAIN(1)) bscan (
      .TCK(tck_pin), .TDI(tdi), .CAPTURE(capture), .SHIFT(shift), .UPDATE(update), .SEL(sel), .TDO(sr[0]),
      .RESET(), .RUNTEST(), .DRCK(), .TMS());
  BUFG buf_tck (.I(tck_pin), .O(tck));
  reg  [ 6:0] bits = 0;
  reg  [ 7:0] addr = 0;
  reg  [31:0] data = 0;
  reg         toggle = 0;
  reg  [31:0] rdata;
  always @(posedge tck)
    if (sel && capture) begin
      sr   <= {addr, rdata};
      bits <= 0;
    end else if (sel && shift) begin
      sr   <= {tdi, sr[39:1]};
      bits <= bits + 1'b1;
    end else if (sel && update && bits == 7'd40) begin
      bits <= 0;
      addr <= sr[39:32];
      data <= sr[31:0];
      toggle <= ~toggle;
    end

  // Commands.
  reg  [2:0] seen = 0;
  wire       go = seen[2] != seen[1];
  reg        hold = 1, phy_run = 0, spi_go = 0, spi_read = 0, arm = 0;
  reg [15:0] spi_addr = 0;
  reg [31:0] spi_out = 0;
  reg  [3:0] watch = 0;
  reg [DEPTH-1:0] look = 0;
  always @(posedge clk) begin
    seen   <= {seen[1:0], toggle};
    spi_go <= 0;
    arm    <= 0;
    if (go)
      case (addr)
        8'h02: hold <= data[0];
        8'h05: spi_addr <= data[15:0];
        8'h06: {spi_go, spi_read, spi_out} <= {2'b10, data};
        8'h09: {spi_go, spi_read} <= 2'b11;
        8'h0c: phy_run <= data[0];
        8'h0d: {arm, watch} <= {1'b1, data[3:0]};
        8'h0e: look <= data[DEPTH-1:0];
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
  reg        last = 0;
  wire       miso;
  always @(posedge clk) begin
    if (spi_go) begin
      busy  <= 1;
      csn   <= 0;
      phase <= 0;
      third <= 0;
      sck   <= 0;
      last  <= 0;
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
            last <= 1;
            if (last) busy <= 0;
          end
        endcase
    end
  end

  // The chip, and the wires to the PHY. A pin of the chip that goes nowhere reads what it drives.
  wire [7:0] uo, uio_out, uio_oe, uio_in;
  wire       mdio_in;
  (* keep *) reg rst_n = 0;
  always @(posedge clk) rst_n <= !hold;
  tt_um_vignesh_nagarajan_vn_chameleon chip (
      .ui_in({csn, sck, sout[63], eth_rxd, eth_rx_clk}), .uo_out(uo),
      .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
  assign uio_in = {uio_out[7:3] & uio_oe[7:3], mdio_in, eth_tx_clk, eth_rx_dv};
  assign eth_txd = uo[3:0];
  assign eth_tx_en = uo[4];
  assign eth_mdc = uo[5];
  assign miso = uo[7];
  assign eth_rstn = phy_run;
  IOBUF io_mdio (.IO(eth_mdio), .I(uio_out[2]), .T(!uio_oe[2]), .O(mdio_in));

  // The watcher. It drives nothing that the chip or the PHY can see.
  // {COL, RXERR, MDIO driven, MDIO, MDC, TX_EN, TXD, TX_CLK, RX_DV, RXD, RX_CLK}
  reg [15:0] w0 = 0, w1 = 0, w2 = 0;
  wire rx_start = w1[5] && !w2[5], tx_start = w1[11] && !w2[11], mdc_rise = w1[12] && !w2[12];
  reg [31:0] n_rx = 0, n_tx = 0, n_err = 0, n_rxclk = 0, n_txclk = 0, ticks = 0;
  always @(posedge clk) begin
    w0 <= {eth_col, eth_rxerr, uio_oe[2], mdio_in, uo[5], uo[4], uo[3:0], eth_tx_clk, eth_rx_dv, eth_rxd, eth_rx_clk};
    w1 <= w0;
    w2 <= w1;
    ticks <= ticks + 1'b1;
    if (rx_start) n_rx <= n_rx + 1'b1;
    if (tx_start) n_tx <= n_tx + 1'b1;
    if (w1[14] && !w2[14]) n_err <= n_err + 1'b1;
    if (w1[0] && !w2[0]) n_rxclk <= n_rxclk + 1'b1;
    if (w1[6] && !w2[6]) n_txclk <= n_txclk + 1'b1;
  end
  // A recording starts at RX_DV (watch[0]), TX_EN ([1]) or MDC ([2]), and takes every clock, or
  // with [3] every fourth, until it is full. Block RAMs of 4096 x 8 (see fpga/acorn/top.v).
  reg [DEPTH:0] fill = 0;
  reg           rolling = 0;
  wire          take = rolling && !fill[DEPTH] && (!watch[3] || ticks[1:0] == 0);
  always @(posedge clk) begin
    if (arm) {rolling, fill} <= 0;
    else if (!rolling) rolling <= (watch[0] && rx_start) || (watch[1] && tx_start) || (watch[2] && mdc_rise);
    else if (take) fill <= fill + 1'b1;
  end
  wire [15:0] seen_there;
  reg  [DEPTH-12:0] bank = 0;
  always @(posedge clk) bank <= look >> 12;
  genvar n, bk;
  generate
    for (n = 0; n < 2; n = n + 1) begin : store
      wire [7:0] outs[0:(1<<(DEPTH-12))-1];
      for (bk = 0; bk < 1 << (DEPTH - 12); bk = bk + 1) begin : part
        (* ram_style = "block" *) reg [7:0] mem[0:4095];
        reg [7:0] out;
        always @(posedge clk) begin
          if (take && fill[DEPTH-1:12] == bk) mem[fill[11:0]] <= w2[8*n+:8];
          out <= mem[look[11:0]];
        end
        assign outs[bk] = out;
      end
      assign seen_there[8*n+:8] = outs[bank];
    end
  endgenerate

  always @*
    case (addr)
      8'h10: rdata = 32'h43484132;  // "CHA2"
      8'h11: rdata = {DEPTH[7:0], DIV[7:0], 8'd0, rolling, busy, phy_run, fill[DEPTH], 1'b0, locked, rst_n, hold};
      8'h12: rdata = spi_in;
      8'h1a: rdata = {16'd0, w2};
      8'h1b: rdata = ticks;
      8'h20: rdata = n_rx;
      8'h21: rdata = n_tx;
      8'h22: rdata = n_err;
      8'h23: rdata = n_rxclk;
      8'h24: rdata = n_txclk;
      8'h0e: rdata = {16'd0, seen_there};
      default: rdata = 32'hffffffff;
    endcase

  assign led = {eth_rx_dv, eth_tx_en, !hold, ticks[24]};
endmodule

`default_nettype wire
