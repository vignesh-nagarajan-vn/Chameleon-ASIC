// Testbench for the chip core (chameleon_chip): the Tiny Tapeout pins only.
`default_nettype none
`timescale 1ns / 1ps

module chip_tb;
  reg clk = 0;
  reg rst_n = 0;
  reg ena = 1;
  reg [7:0] ui_in = 8'h80;  // HOST_CS_N high
  reg [7:0] uio_in = 0;
  wire [7:0] uo_out, uio_out, uio_oe;

  chameleon_chip dut (
      .clk(clk), .rst_n(rst_n), .ena(ena), .ui_in(ui_in), .uio_in(uio_in),
      .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe));
endmodule
