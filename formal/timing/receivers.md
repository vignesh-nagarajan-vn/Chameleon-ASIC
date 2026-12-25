# Timing Proofs for the Other Receivers

[README.md](README.md) has the 10BASE-T receiver. These two programs do the same for USB low speed, CAN and both UART receivers.

```bash
python3 formal/timing/lane_rx.py        # USB low speed and CAN, about 15 s
python3 formal/timing/uart_rx.py        # both UART receivers, about 25 s
```

They need Python only. `--long` adds offsets and bit rates. It did not finish in 14 minutes, so nothing here rests on it.

## What Is Proved

**For any data and any length, every bit is received once and in order, if the sender's clock is off by at most d and no edge is more than J from its place.** The clock may wander inside its limit from bit to bit. Each edge moves on its own. One step more (1/10,000 of a clock, or of an engine slot) and a bit can be lost.

| Receiver | d = 0 | d = 0.5% | d = 1.5% | J = 0: bits longer, shorter by up to |
|---|---|---|---|---|
| USB low speed, 1.5 Mbit/s | 158.3 ns | 146.7 ns | 123.3 ns | 7.14%, 6.79% |
| CAN, 1 Mbit/s | 241.7 ns | 104.2 ns | 79.2 ns | 5.00%, 4.67% |
| CAN, 500 kbit/s | 491.7 ns | 216.7 ns | 166.7 ns | 5.00%, 4.83% |

| Receiver | d = 0 | d = 0.5% | d = 2% | J = 0: bits longer, shorter by up to |
|---|---|---|---|---|
| `lane_uart_rx`, 1 Mbaud | 241.7 ns | 219.2 ns | 151.7 ns | 6.25%, 5.37% |
| `uart_rx`, 500 kbaud | 233.3 ns | 188.3 ns | 53.3 ns | 2.59%, 2.50% |
| `uart_rx`, 1 Mbaud | 100.0 ns | 77.5 ns | 10.0 ns | 2.22%, 2.22% |
| `uart_rx`, 3.75 Mbaud | 33.3 ns | 27.3 ns | 9.3 ns | 2.78%, 2.50% |

## How It Works

[search.py](search.py) holds the state that README.md describes: the receiver's registers, the sender's place in its frame, and the set of positions of the sender's edge between two looks of the receiver. It applies every next bit, every move of an edge and every length of a bit until nothing new is reached. The receivers are the golden model's own `Lane` and `Engine`, and the UART programs are the assembled files of `programs/`.

- **USB.** The sender may change the line after 1 to 7 bits, because a stuff bit follows six ones. SYNC is such a stream too.
- **CAN.** 1 to 5 equal bits, then the frame's tail with its 11 ones, then a pause of any length, then the next frame.
- **UART.** A pause of any length, a start bit, 8 free bits, a stop bit. Every frame ends in the idle state it began in, so one frame covers all of them. The data bits are free at each step, so all bytes and all sequences of bytes are covered.

When one step more fails, the program walks back through the states to a concrete line, and runs that line on a fresh model, clock by clock. In all cases the wrong bit or byte appears there.

## The Same Bounds by Hand

L is the clocks per bit in the receiver, d the relative clock offset, times are in clocks.

**USB: 2J + 280d <= 19.** With `IDLE_BITS` 0 every edge restarts the bit timer. The samples then fall at 20, 60, 100 and so on. A run of m bits lasts 40m clocks and must hold exactly m samples, so it may be 19 clocks short or 20 long. The longest run has 7 bits.

**CAN: 2J + 5Ld <= L/4 - 1.** An edge restarts the bit timer only within a quarter bit of its expected place. The longest run has 5 bits. If all edges are used, all samples are right. If one can be missed, so can the next ones, and any drift adds up until a bit is lost.

So CAN has a jump at d = 0. Without drift nothing adds up, and an edge may move by almost a quarter bit, 2J <= L/2 - 1. With any drift at all, half of that is safe.

**`lane_uart_rx`: 2J + 9Ld <= L/2 - 1 and 2J + 8Ld <= L/2.** The timer works as for USB. The longest runs are 8 ones with the stop bit, which must not come out short, and the start bit with 7 zeros, which must not come out long.

**`uart_rx`: 2J + 36Td <= T**, with T a quarter bit. The start bit is seen less than one tick late, and the last data bit and the stop bit are read 34 and 37 ticks later. If a tick is not a whole number of slots, the ticks are up to a slot early or late, and the program counts that exactly. A fast sender has a second limit of 2.5%: past it the program comes back to its wait later in every frame.

The programs compare these with the search. They agree to one step in every row.

## Against the Standards

- **USB.** [USB 2.0](https://www.usb.org/document-library/usb-20-specification) allows 164 ns of error between two edges that come from a device, and 141 ns from the host, with clocks and hubs in it (table 7-5). The lane takes 316.7 ns. But the budget is for the crossing of D+ and D-, and the chip takes its data from D- alone. So 152.7 and 175.7 ns are left for D- to change apart from the pair. Table 7-10 allows both lines to be low for up to 210 ns at a change. If all of that and the whole budget came together, a bit could be lost.
- **USB, read more strictly.** Section 7.1.15.1 also speaks of a window of a quarter bit, 166.7 ns, around the nominal place of an edge. If each edge may use all of it on its own, the lane is 8.3 ns short.
- **CAN.** ISO 11898-1 is not open to us. Bosch's paper [The Configuration of the CAN Bit Timing](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/8bit/19248/1/Bosch_The%20Configuration%20of%20the%20CAN%20Bit%20Timing.pdf) gives 1.58% as the largest tolerance of each clock, for up to 125 kbit/s. With both clocks 1.58% off in opposite directions the lane still works, at 1 Mbit/s with 37.7 ns of edge movement.
- **UART.** There is no standard for the receiver. Maxim's note [AN2141](https://hallaweb.jlab.org/tech/Detectors/public_html/manuals/chip_specs/M-Z/maxim/lvds_maxim/AN2141.pdf) gives 3.3% for a normal link and 2% for a bad one. `uart_rx` meets the second at most rates, and the first at none.

## Where the Proofs Disagree With This Repository

**`uart_rx` just above a divider of 1.** Its README names dividers from 1 to 4.9 and senders 1% fast or slow. At a divider of 1.059 (3.54 Mbaud) the limit is 0.29% for a fast sender, and at 1.086 it is 0.24%. The ticks are whole slots there, so some are twice as long as others. A simulation of the whole model shows it: with a steady sender 0.5% fast and no jitter, 2 of 300 zero bytes come out wrong. The tests had used the dividers 1, 2, 3 and 4.88, where the limit is above 2%. Dividers from 2 to 4 take at least 1.46%.

**CAN at -4.8%.** The table in [rates.md](../../docs/rates.md) says that `can_rx` passes with a sender 4.8% slow. It does, with the two frames of that test. The proof puts the limit at 4.76%, and at 4.8% more than a quarter of random frames lose a bit in simulation. A real CAN bus is far from this.

The other numbers agree. `usb_ls_rx` passes from -6.5% to +7.0%, and the limits are -6.67% and +7.28%. The 0.6% in [limitations.md](../../docs/limitations.md) is about the CAN sender during arbitration. That is another program, and these proofs do not cover it.

## What They Leave Out

- **Noise.** An edge is late or early. There are no extra edges.
- **Analog effects.** The receiver looks at the line at one instant, and reads the old level or the new one. That is also what a synchronizer does.
- **The rest of the receiver.** For USB and CAN the proof ends at the bits that leave the line decoder. Destuffing, CRC and the programs behind them are not part of it, nor is the end of a USB packet. For the UARTs the program is part of it, and the host has to read in time.
- **The ACK slot of CAN** comes from another node. Its edges are given the same limits as all others.
- **The RTL.** The receiver here is the golden model.

Tests: [test_timing_lane_rx.py](../../tools/tests/test_timing_lane_rx.py) and [test_timing_uart_rx.py](../../tools/tests/test_timing_uart_rx.py). They check that the bounds are tight, that every part of a frame is reached, and that wrong lane settings, a sender without stuffing, four damaged programs and an engine that is too slow are rejected.
