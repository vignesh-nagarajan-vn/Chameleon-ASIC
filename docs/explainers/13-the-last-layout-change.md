# The last layout change

## The problem

The layout met timing, but the tool printed 206 slew warnings. Slew is how long a signal takes to go from 0 to 1. A slow edge is not an error by itself. It makes the timing numbers less certain, because the library was characterized for faster edges. The slack left in the slow corner was also thin: 0.253 ns of a 16.7 ns clock.

## Why the first try failed

The first try (D-34) added a repair step after routing was planned and asked for 30% margin. Slew warnings went from 206 to 209 and slack fell to 0.075 ns. It treated the symptom, so it was turned down.

## What the timing report said

Counting warnings hides the cause. Listing the pin that drives each one showed that 32 small gates were behind all 206. Each drove a wire that was longer than the tool had estimated when it placed the cells. The repair step had looked at the estimate and seen nothing to fix.

## What changed

Three lines in `src/config.json`, and nothing in the RTL:

- No wire may be longer than 400 µm without a buffer.
- Repair aims for half the allowed slew and 60% of the allowed load, so an estimate that is too short still leaves room.

## Results

| | Before | After |
|---|---|---|
| Slack in the slow corner | +0.253 ns | +0.897 ns |
| Slew warnings | 206 | 32 |
| Capacitance warnings | 40 | 7 |
| Fanout warnings | 29 | 5 |
| Cells | 38,769 | 39,531 |

The numbers are from CI `gds` runs 50853495624 and 50956439588. The layout to submit comes from a newer LibreLane with the same settings. It has one cell less and +0.890 ns ([netlist checks](../netlist-checks.md)).

## What it costs

762 more cells, or 2%. The chip had the room: standard cells fill 56.1% of the area.

## Why stop here

The 32 slew warnings left are in the slow corner only, and setup and hold are met there. The paths through them have at least 1.17 ns to spare ([layout margin](../layout-margin.md)). Every new layout has to be checked again from the start, and the next fix would gain less than this one did.

## How we know it is still the same chip

The RTL file is identical, byte for byte. Yosys EQY proved the new netlist equivalent to it. The chip tests also pass on the new netlist, without delays and with the delays of the slow corner ([netlist-checks.md](../netlist-checks.md)).
