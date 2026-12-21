// Behavioral stand-in for the IHP 1024 x 32 SRAM macro that holds Chameleon's
// program memory, for Verilator. Same port as src/sram_bb.v and the same
// cycle behavior as the IHP functional model in test/sram_model: a write with
// a bit mask, a registered read, and DOUT that holds between reads. BIST
// ports are ignored (Chameleon ties them off).
`default_nettype none

/* verilator lint_off UNUSEDSIGNAL */
module RM_IHPSG13_1P_1024x32_c2_bm_bist (
    input  wire        A_CLK,
    input  wire        A_MEN,
    input  wire        A_WEN,
    input  wire        A_REN,
    input  wire [9:0]  A_ADDR,
    input  wire [31:0] A_DIN,
    input  wire        A_DLY,
    output wire [31:0] A_DOUT,
    input  wire [31:0] A_BM,
    input  wire        A_BIST_CLK,
    input  wire        A_BIST_EN,
    input  wire        A_BIST_MEN,
    input  wire        A_BIST_WEN,
    input  wire        A_BIST_REN,
    input  wire [9:0]  A_BIST_ADDR,
    input  wire [31:0] A_BIST_DIN,
    input  wire [31:0] A_BIST_BM
);
  reg [31:0] mem[0:1023];
  reg [31:0] dout;
  assign A_DOUT = dout;

  wire [31:0] merged = (mem[A_ADDR] & ~A_BM) | (A_DIN & A_BM);

  always @(posedge A_CLK) begin
    if (A_MEN && A_WEN) begin
      mem[A_ADDR] <= merged;
      if (A_REN) dout <= merged;
    end else if (A_MEN && A_REN) begin
      dout <= mem[A_ADDR];
    end
  end
endmodule
/* verilator lint_on UNUSEDSIGNAL */
