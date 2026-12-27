// The rules of an I2C bus, as assertions. They watch the two wires and what the chip
// does to them, and know nothing else about the chip. The times are those of the I2C
// specification (UM10204, table 10), in clocks of 60 MHz.
`include "rules.svh"

module i2c_rules (
    input logic clk, on,
    input logic scl, sda,             // the wires, after the pull-ups
    input logic [1:0] oe, out,        // the chip's own drivers: SDA, SCL
    input logic standard_mode         // up to 100 kHz, otherwise up to 400 kHz
);
  default clocking @(posedge clk); endclocking
  default disable iff (!on);

  int low, high, still, quiet, hold, bits;
  wire start = $fell(sda) && scl && $past(scl);
  wire stop  = $rose(sda) && scl && $past(scl);

  always_ff @(posedge clk) begin
    low   <= scl ? 0 : low + 1;                     // clocks since SCL fell
    high  <= scl ? high + 1 : 0;                    // clocks since SCL rose
    still <= $changed(sda) ? 1 : still + 1;         // clocks since SDA moved
    hold  <= start ? 1 : hold + 1;                  // clocks since the last START
    quiet <= !on ? 1000 : stop ? 1 : quiet + 1;     // clocks since the last STOP
    if (!on || start || stop) bits <= 0;
    else if ($rose(scl)) bits <= bits == 9 ? 1 : bits + 1;
  end

  // Open drain: a line is pulled low or let go, never driven high
  open_drain: assert property ((oe & out) == 0)
    else `BROKEN("open_drain");

  // SDA moves while SCL is low. If it moves while SCL is high, that is a START or a
  // STOP, and those only come between bytes
  sda_stable: assert property (start || stop |-> bits <= 1)
    else `BROKEN("sda_stable");

  clock_low: assert property ($rose(scl) |-> low >= (standard_mode ? 282 : 78))
    else `BROKEN("clock_low");
  clock_high: assert property ($fell(scl) |-> high >= (standard_mode ? 240 : 36))
    else `BROKEN("clock_high");
  data_setup: assert property ($rose(scl) |-> still >= (standard_mode ? 15 : 6))
    else `BROKEN("data_setup");
  start_setup: assert property (start |-> high >= (standard_mode ? 282 : 36))
    else `BROKEN("start_setup");
  start_hold: assert property ($fell(scl) && bits == 0 |-> hold >= (standard_mode ? 240 : 36))
    else `BROKEN("start_hold");
  stop_setup: assert property (stop |-> high >= (standard_mode ? 240 : 36))
    else `BROKEN("stop_setup");
  bus_free: assert property (start && quiet < 1000 |-> quiet >= (standard_mode ? 282 : 78))
    else `BROKEN("bus_free");

  c_restart: cover property (start && quiet > hold) `SEEN("a repeated START");
  c_stretch: cover property (!scl && !oe[0] && low > 200) `SEEN("a clock that the target stretches");
endmodule
