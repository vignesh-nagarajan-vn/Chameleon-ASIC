// The rules of a UART line, 8N1, as assertions on the wire.
`include "rules.svh"

module uart_rules (
    input logic clk, on,
    input logic line,
    input real bit_clocks             // the length of a bit
);
  default clocking @(posedge clk); endclocking
  default disable iff (!on);

  logic busy;
  int age;                            // clocks since the start bit began
  real place;                         // the same in bits
  assign place = real'(age) / bit_clocks;
  wire at_edge = $changed(line) && busy;

  always_ff @(posedge clk) begin
    age <= age + 1;
    if (!on) busy <= 0;
    else if (!busy && $fell(line)) begin busy <= 1; age <= 1; end
    else if (busy && place >= 9.5) busy <= 0;
  end

  // Every edge is on the boundary of a bit, to 5 clocks (83 ns) and 0.2 %
  edge_in_place: assert property (at_edge |->
      (place - $floor(place + 0.5)) * bit_clocks <= 5.0 + 0.002 * age &&
      ($floor(place + 0.5) - place) * bit_clocks <= 5.0 + 0.002 * age)
    else `BROKEN("edge_in_place");
  stop_bit: assert property (busy && place >= 9.1 |-> line)
    else `BROKEN("stop_bit");

  c_next: cover property (!busy && $fell(line) && place < 10.6) `SEEN("two UART bytes back to back");
endmodule
