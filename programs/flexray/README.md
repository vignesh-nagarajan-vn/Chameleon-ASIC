# FlexRay

Public draw #38, group (a): static frames at 10 Mbit/s, the full rate, on both channels'
CRCs.

| Role | Program | New words |
| --- | --- | --- |
| Sender | `programs/lfast/lfast_tx.cham`, lane clock 6.0, pin inverted | the bits in memory |
| Receiver | `programs/spdif/spdif_rx.cham`, lane clock 6.0, sync pattern 0110 | none |

A bit is 100 ns, 1.5 engine ticks, so a lane keeps the bit clock on both sides. The host
adds the start sequences of frame and byte, the 11-bit header CRC and the 24-bit frame
CRC, and checks them on the way back. The receiver starts at the end of the transmission
start sequence. One low bit of it is enough, because a network can cut the rest.

The receive lane has `IDLE_BITS` 0, so every edge sets its bit clock. With 6 clocks per bit the
edge window of the DPLL is one clock (docs/architecture.md, DPLL), and a partner that is 0.5 %
fast fell out of it. Now 1 % fast and 1 % slow both work.

Source: [FlexRay Protocol Specification 2.1
A](https://www.plus.ac.at/wp-content/uploads/2021/02/FlexRayCommunicationSystem.pdf),
3.2, 4.2 to 4.5, appendix A. Opened and compared on 2026-12-25. Could not be opened:
version 3.0.1 and ISO 17458-2 (not free). Frame, bits and both CRCs agree with it.

The host gives the receiver an order for each frame: how many words, and where in memory
(`spdif_rx.cham`). Two orders can wait, so frames may follow each other closely. In four
[recordings](../../docs/recordings.md) of a real network the receiver reads the same frames
as sigrok.

Limits: the sender has one frame at a time in memory. No media access: no communication cycle, no slot
timing and no clock correction between nodes. No voting over 8 samples a bit. A
transceiver gives the levels.
