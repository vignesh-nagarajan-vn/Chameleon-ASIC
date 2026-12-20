# The crossbar: any signal to any pin

## What it is

An engine has eight output pins and eight input pins of its own, numbered 0 to 7. They are not chip pins. The crossbar is the switchboard between the two. The host writes one register per chip pin to say which engine pin drives it, and one register per engine to say which chip pins it listens to.

Without it, a program would only work on the pins it happened to be wired to. With it, the same I2C program runs on any pair of pins, two engines can share a pin, and one engine can be moved without touching its code. This is most of what "reprogrammable" means at the board level.

## What each pin can do

The chip has 5 input pins, 6 output pins and 8 bidirectional pins for protocols.

- **Source.** Any of the 32 engine pins, a lane's line pair (once lanes exist), any input pin passed straight through, or a constant.
- **Output enable.** On bidirectional pins, a second selector decides when the pin drives. It usually follows the engine's own output enable.
- **Invert.** Flips the value.
- **Open drain.** The pin only ever pulls low or lets go. I2C and 1-Wire need this, because several devices share one wire and a resistor pulls it high. An engine can then write plain 0s and 1s.
- **Glitch filter.** On input pins, a new level counts only after it has held for 1, 2, 4 or 8 clocks. At 60 MHz, 4 clocks is 67 ns.

## Why the timing is fixed

Engine programs count clocks, so the crossbar must add the same delay on every route. An engine's output reaches the pad 2 clocks after the slot that wrote it. An input is seen 3 clocks after it arrives, plus the filter length. Two of those 3 clocks are the synchronizer, which any signal from outside the chip's clock needs.

Passthrough also goes through the synchronizer, so it takes 3 clocks (50 ns). PLAN section 5.7 hoped for one. A raw path from pad to pad would be faster, but an engine could not then replace bits cleanly, because its own view of the line would be late.

## After reset

The registers reset to a fixed map: engine 0 on the output pins, engine 1 on the bidirectional pins, and the first eight input pins on every engine. No bidirectional pin drives until a program turns it on, so the chip is safe on a live bus.

## What it costs

The chip grew by 4,311 cells and 407 flops when the fixed map became the crossbar (`docs/area/top.txt`), against an estimate of 2,500 cells. Nearly all of it is the selectors: 22 selectors with up to 64 choices each on the output side and 32 with 13 choices on the input side. Removing register readback would save about 270 cells, so it stayed.

## How it is tested

- Expect tests in `hw/test/test_crossbar.ml` drive each of the 64 source codes alone and check that exactly the right selectors see it. They also cover open drain, inversion, latency and the filter's pulse limits.
- `test/test_crossbar_chip.py` runs through the chip pins. Engine 2 sends a UART message, the testbench adds 3-clock glitches to the wire, and engine 3 receives it behind a 4-clock filter. With the filter set to 2 clocks the same test fails, so the filter is doing the work.

These tests were written by the session that wrote the RTL, so they are not independent verification.
