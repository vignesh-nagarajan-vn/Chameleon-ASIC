# Miller code

Public draw #15, group (a). All words are new.

| Role | Program |
| --- | --- |
| Reader (sender) | `miller_tx.cham` |
| Card (receiver) | `miller_rx.cham` |

This is the modified Miller code of ISO/IEC 14443-2 type A at 106 kbit/s: a 1 is a
pause in the middle of the bit, a 0 is a pause at its start, or nothing after a 1. The
test sends REQA, ANTICOLLISION and a longer frame.

Source: ISO/IEC 14443-2 and 14443-3, known from general use. Not opened in this
session, and the standard is not free.

The receiver takes the time from every pause, so it follows a jitter of 0.4 us in the
test. Limits: the pin is the envelope. The 13.56 MHz carrier needs a front end. The
receiver does not tell a last 0 from the 0 that ends each frame: the host drops it.
