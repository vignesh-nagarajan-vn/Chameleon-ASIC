`default_nettype none
`timescale 1ns / 1ps

/* This testbench just instantiates the module and makes some convenient wires
   that can be driven / tested by the cocotb test.py.
*/
module tb ();

  // Dump the signals to a FST file. You can view it with gtkwave or surfer.
  initial begin
    $dumpfile("tb.fst");
    $dumpvars(0, tb);
    #1;
  end

  // Wire up the inputs and outputs:
  reg clk;
  reg rst_n;
  reg ena;
  reg [7:0] ui_in;
  reg [7:0] uio_in;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;

`ifdef PAD_DELAY_NS
  // Transport delay between the chip and the pins the tests see
  // (scripts/rates.py). The clock and reset are not delayed.
  wire [7:0] uo_core, uio_core, oe_core;
  reg [7:0] ui_pad, uio_pad, uo_pad, uio_out_pad, oe_pad;
  always @(ui_in) ui_pad <= #(`PAD_DELAY_NS) ui_in;
  always @(uio_in) uio_pad <= #(`PAD_DELAY_NS) uio_in;
  always @(uo_core) uo_pad <= #(`PAD_DELAY_NS) uo_core;
  always @(uio_core) uio_out_pad <= #(`PAD_DELAY_NS) uio_core;
  always @(oe_core) oe_pad <= #(`PAD_DELAY_NS) oe_core;
  assign uo_out = uo_pad;
  assign uio_out = uio_out_pad;
  assign uio_oe = oe_pad;
`else
  wire [7:0] ui_pad = ui_in;
  wire [7:0] uio_pad = uio_in;
  wire [7:0] uo_core, uio_core, oe_core;
  assign uo_out = uo_core;
  assign uio_out = uio_core;
  assign uio_oe = oe_core;
`endif

  // Chameleon top module (generated from hw/):
  tt_um_vignesh_nagarajan_vn_chameleon user_project (
      .ui_in  (ui_pad),   // Dedicated inputs
      .uo_out (uo_core),  // Dedicated outputs
      .uio_in (uio_pad),  // IOs: Input path
      .uio_out(uio_core), // IOs: Output path
      .uio_oe (oe_core),  // IOs: Enable path (active high: 0=input, 1=output)
      .ena    (ena),      // enable - goes high when design is selected
      .clk    (clk),      // clock
      .rst_n  (rst_n)     // not reset
  );

endmodule
