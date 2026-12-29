// The Artix-7 cells of top.v, for simulation, and a board around it. The JTAG port is a whole
// TAP with the instruction USER1, so host.c scans it as it scans the real one.
`default_nettype none
module IBUFDS (input wire I, IB, output wire O);
  assign O = I;
endmodule
module BUFG (input wire I, output wire O);
  assign O = I;
endmodule
module BUFGCTRL (input wire I0, I1, CE0, CE1, S0, S1, IGNORE0, IGNORE1, output wire O);
  reg en;
  always @* if (!I0) en = CE0 && S0;
  assign O = I0 && en;
endmodule
module IOBUF (inout wire IO, input wire I, T, output wire O);
  assign IO = T ? 1'bz : I;
  assign O  = IO;
endmodule
module PLLE2_ADV #(
    parameter CLKFBOUT_MULT = 1, DIVCLK_DIVIDE = 1, CLKIN1_PERIOD = 0.0, CLKOUT0_DIVIDE = 1, STARTUP_WAIT = ""
) (
    input wire CLKIN1, CLKIN2, CLKINSEL, CLKFBIN, RST, PWRDWN, DCLK, DEN, DWE,
    input wire [6:0] DADDR, input wire [15:0] DI,
    output wire CLKFBOUT, CLKOUT0, LOCKED);
  assign CLKFBOUT = CLKIN1;
  assign CLKOUT0  = CLKIN1;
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
    if (st == CDR) idcode <= 32'h13636093;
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

// A flash memory that answers 0x9F, 0x03, 0x05, 0x5A, and remembers in `written` if a whole command
// came that does not read. Byte A of it is A * 7 + (A >> 8).
module flash (input wire cs, sck, mosi, output reg miso);
  reg [31:0] n = 0;
  reg [7:0] op, out;
  reg [23:0] a;
  reg written = 0;
  wire [31:0] id = 32'h0102194d;
  always @(posedge cs) begin
    if (n == 8 && !(op == 8'h9f || op == 8'h03 || op == 8'h05 || op == 8'h5a)) written <= 1;
    n <= 0;
  end
  always @(posedge sck) if (!cs) begin
    if (n < 8) op <= {op[6:0], mosi};
    else if (n < 32) a <= {a[22:0], mosi};
    n <= n + 1;
  end
  wire [31:0] k = op == 8'h9f ? n - 8 : op == 8'h05 ? n - 8 : op == 8'h5a ? n - 40 : n - 32;
  wire [23:0] at = a + k[26:3];
  always @(negedge sck) if (!cs) begin
    out = op == 8'h9f ? id[8*(3-k[4:3])+:8] : op == 8'h05 ? {7'd0, written} : op == 8'h5a ? 8'h53 : at[7:0] * 8'd7 + at[15:8];
    miso <= out[7-k[2:0]];
  end
endmodule
module STARTUPE2 (
    input wire USRCCLKO, USRCCLKTS, USRDONEO, USRDONETS, CLK, GSR, GTS, KEYCLEARB, PACK, output wire PREQ, CFGCLK, CFGMCLK, EOS);
  // the first three clocks do not come out (UG470)
  reg [1:0] n = 0;
  always @(negedge USRCCLKO) if (n != 3) n <= n + 1;
  assign board.f_sck = USRCCLKO && n == 3;
  assign PREQ = 0, CFGCLK = 0, CFGMCLK = 0, EOS = 1;
endmodule

module board (input wire clk, tck, tms, tdi, input wire [3:0] drive, input wire [3:0] value, output wire tdo, output wire [3:0] w);
  tri1 [3:0] net;
  genvar g;
  generate for (g = 0; g < 4; g = g + 1) assign net[g] = drive[g] ? value[g] : 1'bz; endgenerate
  assign w = net;
  wire [3:0] led;
`ifdef FLASH
  wire f_sck, f_cs, f_mosi, f_miso;
  flash memory (.cs(f_cs), .sck(f_sck), .mosi(f_mosi), .miso(f_miso));
`endif
  chameleon_acorn #(.DEPTH(`ifdef DEPTH `DEPTH `else 15 `endif)) dut (
      .clk200_p(clk), .clk200_n(!clk), .w0(net[0]), .w1(net[1]), .w2(net[2]), .w3(net[3]),
`ifdef FLASH
      .f_cs(f_cs), .f_mosi(f_mosi), .f_miso(f_miso), .f_wp(), .f_hold(),
`endif
      .led(led));
endmodule
`default_nettype wire
