// The Artix-7 cells of top.v, for simulation, and the board around it. The JTAG port is a whole
// TAP with the instruction USER1, so host.c scans it as it scans the real one. The PHY is in sim.cpp.
`default_nettype none
module BUFG (input wire I, output wire O);
  assign O = I;
endmodule
module IOBUF (inout wire IO, input wire I, T, output wire O);
  assign IO = T ? 1'bz : I;
  assign O  = IO;
endmodule
module PLLE2_ADV #(
    parameter CLKFBOUT_MULT = 1, DIVCLK_DIVIDE = 1, CLKIN1_PERIOD = 0.0, CLKOUT0_DIVIDE = 1, CLKOUT1_DIVIDE = 1, STARTUP_WAIT = ""
) (
    input wire CLKIN1, CLKIN2, CLKINSEL, CLKFBIN, RST, PWRDWN, DCLK, DEN, DWE,
    input wire [6:0] DADDR, input wire [15:0] DI,
    output wire CLKFBOUT, CLKOUT0, CLKOUT1, LOCKED);
  assign CLKFBOUT = CLKIN1;
  assign CLKOUT0  = CLKIN1;
  assign CLKOUT1  = 0;  // the PHY of the model has its own clock
  assign LOCKED   = 1;
endmodule
module BSCANE2 #(parameter JTAG_CHAIN = 1) (
    input wire TDO, output wire TCK, TDI, TMS, output reg CAPTURE, SHIFT, UPDATE, output wire SEL, RESET, RUNTEST, DRCK);
  reg [5:0] ir = 6'h09, irs;
  reg [3:0] st = 15;
  assign TCK = board.tck;
  assign TDI = board.tdi;
  assign TMS = board.tms;
  assign SEL = ir == 6'h02;
  assign RESET = 0, RUNTEST = 0, DRCK = 0;
  reg [31:0] idcode;
  localparam RTI = 0, SDR = 1, CDR = 2, SHDR = 3, E1DR = 4, UDR = 5, SIR = 6, CIR = 7, SHIR = 8, E1IR = 9, UIR = 10, TLR = 15;
  always @(posedge TCK) begin
    case (st)
      TLR: st <= TMS ? TLR : RTI;
      RTI, UDR, UIR: st <= TMS ? SDR : RTI;
      SDR: st <= TMS ? SIR : CDR;
      CDR, SHDR: st <= TMS ? E1DR : SHDR;
      E1DR: st <= TMS ? UDR : SHDR;
      SIR: st <= TMS ? TLR : CIR;
      CIR, SHIR: st <= TMS ? E1IR : SHIR;
      E1IR: st <= TMS ? UIR : SHIR;
      default: st <= TLR;
    endcase
    if (st == TLR) ir <= 6'h09;
    if (st == CIR) irs <= 6'h35;
    if (st == SHIR) irs <= {TDI, irs[5:1]};
    if (st == UIR) ir <= irs;
    if (st == CDR) idcode <= 32'h0362d093;  // xc7a35t
    if (st == SHDR) idcode <= {TDI, idcode[31:1]};
  end
  reg tdo;
  always @(negedge TCK) begin
    CAPTURE <= st == CDR;
    SHIFT   <= st == SHDR;
    UPDATE  <= st == UDR;
    tdo     <= st == SHIR ? irs[0] : SEL ? TDO : idcode[0];
  end
  assign board.tdo = tdo;
endmodule

module board (
    input wire clk, tck, tms, tdi, output wire tdo,
    input wire rx_clk, rx_dv, rxerr, tx_clk, input wire [3:0] rxd,
    output wire rstn, mdc, tx_en, output wire [3:0] txd,
    input wire phy_drives, phy_mdio, output wire mdio, chip_drives);
  tri1 net;
  assign net = phy_drives ? phy_mdio : 1'bz;
  assign mdio = net;
  assign chip_drives = dut.uio_oe[2];
  wire [3:0] led;
  wire ref_clk;
  chameleon_arty dut (
      .clk100(clk), .eth_ref_clk(ref_clk), .eth_rstn(rstn), .eth_mdc(mdc), .eth_tx_en(tx_en), .eth_txd(txd),
      .eth_mdio(net), .eth_rx_clk(rx_clk), .eth_rx_dv(rx_dv), .eth_rxerr(rxerr), .eth_tx_clk(tx_clk), .eth_rxd(rxd), .eth_col(1'b0),
      .led(led));
endmodule
`default_nettype wire
