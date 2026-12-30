// The routed netlist gets the recorded inputs of a run, clock by clock, and has to answer with the
// recorded outputs. From clock +from to +to every net goes into a VCD. scripts/livedie/replay.py uses it.
`timescale 1ns / 1ps
module replay ();
  reg clk = 0, rst_n = 0;
  reg [7:0] ui = 8'h80, uio = 0;
  wire [7:0] uo, uio_out, uio_oe;
  reg [1023:0] name;
  // rst_n, ui_in, uio_in, then uio_out, uio_oe, uo_out from before the edge, and which bits of uo_out count
  reg [48:0] rows[0:(1 << 19) - 1];
  reg [48:0] row;
  integer k, last, from, to, wrong;

  tt_um_vignesh_nagarajan_vn_chameleon chip (
      .ui_in(ui), .uo_out(uo), .uio_in(uio), .uio_out(uio_out), .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));

  initial begin
    if (!$value$plusargs("rows=%s", name)) $finish;
    $readmemh(name, rows);
    if (!$value$plusargs("last=%d", last) || !$value$plusargs("from=%d", from) || !$value$plusargs("to=%d", to)) $finish;
    if ($value$plusargs("vcd=%s", name)) $dumpfile(name);
    wrong = 0;
    for (k = 0; k < last; k = k + 1) begin
      row = rows[k];
      #2 {rst_n, ui, uio} = row[48:32];
      #6;
      if (k > 12 && (((uo ^ row[15:8]) & row[7:0]) !== 0 || uio_out !== row[31:24] || uio_oe !== row[23:16])) begin
        wrong = wrong + 1;
        if (wrong < 6) $display("clock %0d: %b %h %h, recorded %b %h %h", k, uo, uio_out, uio_oe, row[15:8], row[31:24], row[23:16]);
      end
      if (k == from) $dumpvars(1, chip);
      if (k == to) begin $dumpflush; $dumpoff; end
      clk = 1;
      #8 clk = 0;
    end
    $display("%0d clocks, %0d wrong", last, wrong);
    $finish;
  end
endmodule
