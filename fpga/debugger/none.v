// In place of the microcontroller, for the first of two placements (build.sh synth).
module hazard3_soc (input wire clk, rst_n, tck, tms, tdi, output wire tdo, output wire [1:0] pull, input wire [1:0] level);
  assign tdo  = 1'b0;
  assign pull = 2'b00;
endmodule
