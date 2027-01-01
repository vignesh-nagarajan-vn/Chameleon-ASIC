# Miller code

Public draw #15, group (a). All words are new.

| Role | Program |
| --- | --- |
| Reader (sender) | `miller_tx.cham` |
| Card (receiver) | `miller_rx.cham` |

This is the modified Miller code of ISO/IEC 14443-2 type A at 106 kbit/s: a 1 is a
pause in the middle of the bit, a 0 is a pause at its start, or nothing after a 1. The
test sends REQA, ANTICOLLISION and a longer frame.

Source: [ECMA-340, 2nd
edition](https://www.ecma-international.org/wp-content/uploads/ECMA-340_2nd_edition_december_2004.pdf),
9.2.1 with table 2, 11.2.1.5. Opened and compared on 2026-12-25. Could not be opened:
ISO/IEC 14443-2 (not free). It describes the same 106 kbit/s code as ISO/IEC 14443-2
type A. The code and the pause agree: 2.95 us, and table 2 allows 2 to 3 us.

The receiver takes the time from every pause, so it follows a jitter of 0.4 us in the
test. Limits: the pin is the envelope. The 13.56 MHz carrier needs a front end. The
receiver does not tell a last 0 from the 0 that ends each frame: the host drops it.

**What the host has to do, and by when.** Read every word within 32 bit times (0.30 ms
at 106 kbit/s) after it came, also in the middle of a frame. Before the 16th bit of the
next frame (0.15 ms after its start) at least one of the two last words of a frame has
to be read. If the host is late, the receiver stands still at a 16th bit and misses
pauses. The frame then has too few or wrong bits. The number of bits at its end agrees
with them, so nothing tells the host. Only the CRC or the check byte inside the frame
can show it. Found by [formal/ontime](../../formal/ontime/README.md#what-it-found).
