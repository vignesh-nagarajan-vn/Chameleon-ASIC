# cec

HDMI-CEC, initiator and follower. Sealed list #2; decoder `cec`.

Pins and configuration: both programs use engine pin 0 as output and as
input 0, routed open drain with a pull-up on the bus.

| Program | Tick | `DIV` | Other settings |
|---|---|---|---|
| `cec_tx` | 150 us | 2250 slots, `0x8CA00` | `OUT_RIGHT` 0, `PULL_BITS` 16 |
| `cec_rx` | 50 us | 750 slots, `0x2EE00` | `IN_RIGHT` 0 |

**Initiator words**, one per block, header first: bits 15:8 data, bit 7 EOM,
bit 6 the level the acknowledge bit must have (0 for one receiver, 1 for a
broadcast). Example: "Standby" from 0 to 4 is `0x0400`, `0x3680`. Queue the
whole frame always. The program gives one RX word per frame: 0 sent, 1 not
acknowledged, 2 arbitration lost. After 1 or 2 it drops the rest of the frame.
It waits for 7 idle bit periods before every frame.

**Follower words**: the host writes the own logical address once (15 for
none). Each received block gives one RX word: bits 8:1 data, bit 0 EOM, bit 9
set on the header. Frames for other devices give nothing. A block is
acknowledged only when the RX FIFO has room for it. A CEC line may take 0.25 ms
to rise, so the start bit may be low 0.2 ms longer than the standard says, and
the acknowledge is let go after 1.4 to 1.5 ms ([slow wires](../../docs/slow-wires.md)).

Tested in [test_cec_chip.py](../../test/test_cec_chip.py): queued frames to
the follower, to an absent device and to all; frames of another device at both
ends of the timing the decoder accepts; a frame cut off by a new start bit; a
lost arbitration and the frame after it. sigrok has to read the same bytes and
acknowledges. The negative control stretches one data bit.
The tests run 250 times faster than real time, and the recording is stretched
250 times for sigrok.

ISA features used: timed waits with `TMO`, `jmp rxf`, `mov y, osr` to keep an
address.

Limits: the 3 and 5 bit period waits for a retry or a new initiator are not
used, 7 is always safe. A follower does not signal line errors. One frame
also ran [at the real rate](../../docs/real-rate.md), outside the chip tests.

Source: the Wikipedia article "Consumer Electronics Control", which gives the
bit times, their tolerances, the sample point, the idle time and the frame
layout. The specification itself (HDMI 1.4, Supplement 1) needs a license
agreement and was not read.

**What the host has to do, and by when.** The FIFO holds two blocks, and a frame can
have more. The next block has to be there 24 ms (one block) after the program took the
last one, or 45 ms after it took the header. If it is late, the acknowledge bit before
it gets too long, and a follower gives the frame up. The program goes on when the block
comes. In a broadcast it then still reports 0 (sent), so do not rely on that 0 if a
block was late. With one receiver the missing acknowledge gives a 1. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
