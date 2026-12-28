# Making the layout route

## The problem

The chip passed its tests, but the layout tool could not connect the cells. A chip is wired on a few metal layers, and on this process only one of them, Metal3, carries horizontal signals. The design asked for far more horizontal wire than Metal3 has. The best attempt was still short by about 12,500 tracks. Spreading the cells out made it worse, because the wires got longer.

## What caused it

Two things, found by asking which cells drive the long wires in the failed layout. Buffers drove 80% of the horizontal wire.

1. **Synthesis added about 7,200 buffers too early.** The PDK's default strategy (`DELAY 4`) builds trees of buffers for speed before any cell has a position. It grouped loads that later landed at opposite ends of the die. Some wires crossed 1.6 mm to reach three loads.
2. **Each engine's state sat in fixed registers.** Four engines share one pipeline, so every state bit needed a 4-way selector into the pipeline and a wire back out to all four copies.

## What changed

- **Area-driven synthesis** (`SYNTH_STRATEGY` `AREA 0`). Buffers are added after placement, where they are needed. This alone took the overflow to zero.
- **Engine state moves in a ring.** Each clock, every engine's state shifts one place. The engine whose turn it is always arrives at the same spot, next to the pipeline, and its result goes in at the other end. The selectors and the long return wires are gone. Programs see no difference.
- **Reset uses the flops' own reset pin.** Before, that pin was tied off with one extra cell per flop, and the reset was rebuilt in logic.
- **The instruction is fetched one clock earlier and held in a register.** Reading the SRAM takes 4.6 ns of a 16.7 ns clock. With the register, that time no longer adds to the execute path. Before this, the slow corner missed 60 MHz.

## Getting to 60 MHz

Two steps, one after the other:

1. **Fetch ahead.** The register for the fetched instruction, the last point above. Without it, the slow corner missed 60 MHz.
2. **Keep time in reserve.** After routing, the slow corner was still 2.3 ns short, because the finished wires came out slower than the estimate. Now the tool repairs timing with a margin of 6 ns before it draws the wires. That gave +1.44 ns after routing. The layout to submit has +0.890 ns.

## Results

| | Before | After |
|---|---|---|
| Global routing overflow | 13,764 | 0 |
| Estimated wire length | 3.73 m | 1.57 m |
| Metal3 in use | 85% | 37% |
| Logic area after synthesis | 0.401 mm² | 0.249 mm² |

Both columns are at 60% placement density. "Before" is the crossbar layout of 2026-12-19.

## What it costs

- The state flops switch every clock, where before each switched once in four. That uses more power.
- The host can only read an engine's state in that engine's slot, so such a read takes 1 to 4 clocks longer. SPI is slow enough that the host never sees it.

## How we know behavior did not change

The lockstep harness compares the RTL with the golden model on every clock. It passed with no change to what it checks, apart from the new `IRQ_CODE` rule (R22), including two long random runs of 150,000 clocks each.
