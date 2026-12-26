# AC'97 link

Public draw #42, group (a). All words are new.

| Role | Program |
| --- | --- |
| Controller (SYNC, SDATA_OUT) | `ac97_controller.cham` |
| Codec (BIT_CLK, SDATA_IN) | `ac97_codec.cham` |

Both repeat a frame of 256 bits from memory and store the frame they receive. In the test
the chip is both sides of the four wires.

Source: [National LM4550 data
sheet](https://courses.csail.mit.edu/6.111/f2008/handouts/labs/LM4550.pdf), AC Link
serial interface. Opened and compared on 2026-12-25. Could not be opened: the AC'97 2.3
specification of Intel (no reachable copy found). It is a codec for this link. Frame,
slots and edges agree with it.

Limits: reduced rate. BIT_CLK is 750 kHz, the real link has 12.288 MHz. An engine makes 15
million steps a second, so it cannot follow two edges of a clock that is so fast. The
codec's BIT_CLK has one low phase that is 0.3 us longer after each frame. RESET# and the
warm reset are not used.
