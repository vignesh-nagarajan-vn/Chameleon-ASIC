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
