// A second top module beside test/tb.v. It writes every pin of the chip on
// every rising clock edge, as the chip's registers see it. The tests and the
// bench stay as they are. Used by playground/record.py.
`timescale 1ns / 1ps

module record ();
  integer file;
  reg [1023:0] name;

  initial begin
    if (!$value$plusargs("record=%s", name)) name = "record.txt";
    file = $fopen(name, "w");
  end

  // rst_n ui_in uio_in, and the outputs from before the edge.
  always @(posedge tb.clk)
    $fdisplay(file, "%b%h%h%h%h%b", tb.rst_n, tb.ui_in, tb.uio_in, tb.uio_out, tb.uio_oe, tb.uo_out);
endmodule
