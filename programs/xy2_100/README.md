# XY2-100 laser scanner link

Public draw #45, group (a). All words are new.

| Role | Program |
| --- | --- |
| Controller, X and Y | `xy2_100_tx.cham` |
| Scanner | `xy2_100_rx.cham` |

The clock is 2 MHz, the nominal rate, with a frame every 10 us. The controller repeats the
last position until the host gives a new one in the other buffer, so a frame is never a
mix of two positions. The host computes the parity bit.

Source: there is no public standard. The frame (type 001, 16 bits of position, even
parity) is known from data sheets of scanner controllers. None was opened in this session.

Limits: no STATUS line and no Z channel, a second engine could take them. The scanner
side hands the host two parts of a frame, one in memory, so a slow host can mix two
frames. The line levels need RS-485 drivers. The sigrok decoder reads 18-bit positions
wrong (it takes 16 of the 18 bits), so the test has 16-bit positions.
