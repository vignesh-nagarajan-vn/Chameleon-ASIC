# FlexRay

Public draw #38, group (a): static frames at 10 Mbit/s, the full rate, on both channels'
CRCs.

| Role | Program | New words |
| --- | --- | --- |
| Sender | `programs/lfast/lfast_tx.cham`, lane clock 6.0, pin inverted | the bits in memory |
| Receiver | `programs/spdif/spdif_rx.cham`, lane clock 6.0, sync pattern 000110 | none |

A bit is 100 ns, 1.5 engine ticks, so a lane keeps the bit clock on both sides. The host
adds the start sequences of frame and byte, the 11-bit header CRC and the 24-bit frame
CRC, and checks them on the way back. The receiver starts at the end of the transmission
start sequence.

Source: ISO 17458-2 and FlexRay Protocol Specification 3.0.1, known from general use. Not
opened in this session.

Limits: one frame at a time from memory. No media access: no communication cycle, no slot
timing and no clock correction between nodes. No voting over 8 samples a bit. A
transceiver gives the levels.
