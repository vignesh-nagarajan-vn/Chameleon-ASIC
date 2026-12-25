# Timing Proofs

A test sends some frames with some jitter. These programs answer the question for all of them.

## The 10BASE-T receiver

```bash
python3 formal/timing/eth10_rx.py
```

It needs Python only and takes a few seconds.

**Result.** At an offset of up to 100 ppm, the lane receives every bit of a frame of any length and any content if no edge is more than 8.328 ns from its place. One grid step more (1.7 ps), and a bit can be lost.

| Sender's clock off by up to | Every edge may move by |
|---|---|
| 0 ppm | 8.333 ns |
| 50 ppm | 8.330 ns |
| 100 ppm | 8.328 ns |
| 200 ppm | 8.323 ns |

**A pin that is slower one way.** Input pins may pass a rising edge later than a falling one. Half of that difference comes off the margin. The same search proves it, here at 100 ppm:

| Rising and falling edges differ by | Every edge may still move by |
|---|---|
| 1 ns | 7.8 ns |
| 3 ns | 6.8 ns |
| 5 ns | 5.8 ns |
| 10 ns | 3.3 ns |

A delay that is the same for all edges costs nothing. [Pin delays](../../docs/pin-delay.md) has the other protocols and what firmware can change on the real chip.

**How it works.** Take the receiver's registers, the sender's place in the bit, and the position of the sender's edge between two clocks of the chip. That is the whole state. The program starts from a preamble with any phase, applies every data bit, every move of an edge and every drift inside the limits, and collects the states it reaches. There are 18, each with a set of positions. Nothing new appears after them, so they cover frames of any length. In each one the received bits are the sent ones.

The receiver in the program is the golden model's own code. The RTL is compared with that model on every clock by lockstep.

**The same bound by hand.** With `IDLE_BITS` 0 every edge restarts the bit timer. At `LDIV` 2.996 the samples then fall 1, 4 and 7 clocks after the edge. So a gap of 2 to 4 clocks gives one sample, and a gap of 5 to 7 gives two. Manchester has only two gaps, of 1 and 2 half bits, which are 3 and 6 clocks. Let J be the most that an edge moves and d the relative clock offset. Two edges k half bits apart are then between 3k(1 - d) - 2J and 3k(1 + d) + 2J clocks apart, and the chip sees that time rounded up or down to a whole clock. Both gaps are read correctly exactly when 3kd + 2J is at most 1. The longer gap decides:

    J <= 1/2 - 3d   clocks of 16.67 ns

The program checks that its search and this formula agree to one grid step.

**It found an error in our own measurements.** The [margin report](../../docs/eth10-rx-margin.md) lists lane settings that received everything in simulation. For `LDIV` 2.000 to 2.496 without jitter it says "all frames received". The proof says that a bit can be lost there. It is right: at +100 ppm, 19 of 20 full-length frames are lost at `LDIV` 2.0. The report had tried four short frames for each offset. The program uses 2.996, so nothing in the chip or the firmware changes. Of all 512 settings from 2.0 up to 4.0, the 128 from 2.500 to 2.996 work, and all 128 reach the bound above.

**What it leaves out.** The bits up to the end of the preamble may be wrong, as Ethernet allows. An edge is late or early, but there are no extra edges from noise. The proof stops at the bits that leave the line decoder. The CRC, the buffer and the engine's program behind it are tested, not proved here. The standard asks for 13.5 ns of jitter, so the receiver is still not compliant.
