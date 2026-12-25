# Pin Delays

How long do the input pins of the real chip take, and do rising and falling edges take the same time? We found no measured figure for this process. The chip samples its pins every 16.67 ns, so a few ns can matter. This page says where, what firmware can change after fabrication, and how to measure it on the first board.

**The assumption here is "a few ns", and it is a guess.** Nothing below is a silicon measurement.

## What a Delay Costs

**The same delay on every edge** costs a receiver with its own bit timer nothing. The proofs allow the sender's edges any position against the chip's clock. It matters where the chip sends a clock and waits for the answer. Those programs were run again with 10 ns added on each data pin in each direction, 20 ns for the round trip ([rates](rates.md)). `spi_controller` still passes at 5 MHz and `jtag` at 3.75 MHz, both at their fastest setting.

**A difference between rising and falling edges** moves them against each other. Relative to the middle, each edge is off by half the difference. That comes off the [proved margins](../formal/timing/README.md), which allow each edge to move on its own:

| Receiver | Sender's clock off by | Proved margin per edge | Left if rising and falling differ by 5 ns |
|---|---|---|---|
| 10BASE-T | 100 ppm | 8.3 ns | 5.8 ns |
| UART, 3.75 Mbaud | 0.5% | 27.3 ns | 24.8 ns |
| UART, 1 Mbaud (`lane_uart_rx`) | 0.5% | 219.2 ns | 216.7 ns |
| CAN, 1 Mbit/s | 0.5% | 104.2 ns | 101.7 ns |
| USB low speed | 1.5% | 123.3 ns | 120.8 ns |

Only 10BASE-T is close. Its row is proved with the skew in the search. The others follow from the proved margin by subtraction. From 16.6 ns of difference on, even a perfect Ethernet sender can lose a bit.

**A difference between two pins** matters for USB, which needs D+ and D-. Put them on neighbouring pins: the demos use `uio[0]` and `uio[1]`, and `uio[2]` and `uio[3]`. The USB receivers are tested with the two lines changing 15 to 205 ns apart ([firmware verification](firmware-verification.md)).

## What Firmware Can Change

The hardware is fixed. These are registers and program words, so they can be tuned on the board:

| Knob | Step | Moves |
|---|---|---|
| `LDIV` | 1/256 clock | The lane's bit period, and with it the sample point after an edge |
| `IDLE_BITS` | 1 bit | How soon an edge may restart the bit timer; 0 is every edge |
| Glitch filter (`XF_UI`, `XF_UIO`) | 1, 2, 4 or 8 clocks | Delays one input pin against another, and hides short spikes |
| `DIV` and delay slots in the program | 1/256 clock, 1 tick | When an engine samples after it moved the clock |
| Crossbar routes | 1 pin | Which pin a signal uses, if one is worse than its neighbour |

They do not reach everything. The sample grid stays 16.67 ns, and no setting undoes a difference between rising and falling edges. For 10BASE-T, all 128 `LDIV` values from 2.500 to 2.996 reach the same margin, so there is nothing to win there.

## How to Measure It on the First Board

Not done yet: there is no chip. The method needs no fast instrument.

1. Feed one input pin a square wave from a source that does not share the chip's clock, for example 1 MHz from a function generator with an exact 50% duty cycle.
2. Record the pin with [capture_replay](../programs/capture_replay/README.md) and count the samples that are high.
3. The samples fall at all phases of the wave. The share of high samples minus one half, times the period, is how much later falling edges arrive than rising ones.
4. Do it again with the source inverted. What changes sign belongs to the source, the rest to the pin.

One capture of 384 samples resolves about 1/384 of the period at best, 2.6 ns at 1 MHz. Many captures are needed for a finer figure, and the phases have to be spread evenly. Then put the measured difference into `formal/timing/eth10_rx.py` in place of the guess.
