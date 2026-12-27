// The rules of SPI mode 0 with a chip select, as assertions on the wires.
`include "rules.svh"

module spi_rules (
    input logic clk, on,
    input logic sck, mosi, cs_n
);
  default clocking @(posedge clk); endclocking
  default disable iff (!on);

  int pulses, width;
  always_ff @(posedge clk) begin
    pulses <= cs_n ? 0 : pulses + int'($rose(sck));
    width  <= $changed(sck) ? 1 : width + 1;
  end

  // The target samples while SCK is high, so MOSI has to stand still
  mosi_stable: assert property (sck && $past(sck) |-> $stable(mosi))
    else `BROKEN("mosi_stable");
  // Mode 0: the clock rests low when a transfer opens and when it closes
  clock_rests_low: assert property ($changed(cs_n) |-> !sck && !$past(sck))
    else `BROKEN("clock_rests_low");
  no_clock_unselected: assert property ($rose(sck) |-> !cs_n)
    else `BROKEN("no_clock_unselected");
  whole_bytes: assert property ($rose(cs_n) |-> pulses % 8 == 0 && pulses > 0)
    else `BROKEN("whole_bytes");
  // 4 clocks are one slot of an engine, the shortest pulse that a program can make
  no_runt_clock: assert property ($changed(sck) && pulses > 0 |-> width >= 4)
    else `BROKEN("no_runt_clock");

  c_long: cover property ($rose(cs_n) && pulses == 8 * 16) `SEEN("an SPI transfer of 16 bytes");
  c_short: cover property ($rose(cs_n) && pulses == 8) `SEEN("an SPI transfer of 1 byte");
endmodule
