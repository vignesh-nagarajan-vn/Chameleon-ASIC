// The program memory as ECP5 block RAM. It takes the place of the SRAM macro, with the same
// ports and the same behaviour on the same clock: a write, a registered read, the written
// word on the output if both are asked for at once, and an output that holds.
//
// One difference: the bit mask A_BM is not used. The chip ties it to all ones (hw/src/chip.ml).
// sram.sby proves that this module and the foundry's model agree for as long as it is.
`default_nettype none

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
  (* ram_style = "block" *)
  reg [31:0] mem[0:1023];
  reg [31:0] dout;
  assign A_DOUT = dout;

  always @(posedge A_CLK) begin
    if (A_MEN && A_WEN) mem[A_ADDR] <= A_DIN;
    if (A_MEN && A_REN) dout <= A_WEN ? A_DIN : mem[A_ADDR];
  end
endmodule

`default_nettype wire
