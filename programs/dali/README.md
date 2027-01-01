# dali

DALI lighting bus (IEC 62386), control device and control gear. Sealed list
#32; decoder `dali`.

- `dali_controller.cham`: the control device. It sends 16-bit forward frames
  and takes 8-bit backward frames.
- `dali_gear.cham`: the control gear. It receives forward frames and sends the
  answer the host gives it.

Pins and configuration, the same for both: TX on engine pin 0, RX on engine
input 0. High is an idle bus. If the bus driver inverts TX, set the
crossbar's invert bit. RX has no invert bit, so its circuit must give high for
an idle bus. Engine only. `OUT_RIGHT` 0, `IN_RIGHT` 0,
`PULL_BITS` 32, `OUT_BASE` 0, `IN_BASE` 0. `DIV` 0x186A0 gives 16 ticks per
half bit, Te = 416.7 us (1200 bit/s).

Controller host words: address byte in bits 31:24, data byte in 23:16, bit 15 =
1 to wait for an answer. Every word gives one reply:

| Reply | Meaning |
|---|---|
| 0 to 255 | The answer |
| 0x100 | No answer |
| 0x200 | An answer that is not a valid frame, for example from several gears at once |
| 0x300 | Sent, no answer asked for |

Example: `0x03A08000` asks short address 1 for its level.

Gear host words: each valid forward frame gives an RX word with the address
byte in bits 15:8 and the data byte in 7:0. To answer, write the answer to bits
31:24 of one TX word within 14 Te (5.8 ms). Addresses, groups and the
rule that some commands must arrive twice are the host's job.

Timing: the gear answers 14 Te after the stop time of the forward frame; the
first edition allows 7 to 22 Te (2.9 to 9.2 ms). DALI-2 asks for 5.5 to 10.5 ms,
and 14 Te is 5.8 ms. The controller waits for an answer until 10.6 ms after the
stop time, so it takes answers of both editions. It keeps the bus idle for 29 Te
after a stop time, more than the 22 Te required, and waits if someone else is
sending. Both receivers follow the middle edge of every bit and reject a frame
with a missing edge, too many or too few bits, or no stop time.

Tested: at 64 times the nominal rate (`DIV` 0x061A), because one frame takes
14 ms at the real rate, in [test_dali_chip.py](../../test/test_dali_chip.py).
sigrok gets a sample rate lower by the same factor. The controller runs
against a gear model, with frames queued back to back, answers near both ends of
the window and a silent gear. The gear runs against a controller model with a
clock 8 % slow and 8 % fast, with a late host answer, a frame of 17 bits, a short
frame and one with a missing edge. The tests measure every half bit and gap,
and check every frame from sigrok. The negative controls are two answers that
overlap and a bit with its halves swapped on the recorded line.

A session that had not read the programs tested them again in
[test_cross_dali_chip.py](../../test/test_cross_dali_chip.py): both ends of the
answer window, clocks 10 % off with jitter, a bus that is busy, frames of 8, 15,
17 and 24 bits, and an answer from a late host. It found no fault. A later test
with python-dali as the judge found one: two gears that both answered yes, 1.1 to
1.6 Te apart, gave 0xFF and not 0x200
([FV-53](../../docs/firmware-verification.md)). It is fixed. Two gears that answer
the same within 0.6 Te still look like one, because their pulses melt together.

ISA features used: timed edge and level waits, `PULL` without blocking.

Limits: the chip tests do not run at the real rate. One query and its answer
ran [at the real rate](../../docs/real-rate.md), outside them. The controller checks that the
bus is free before a frame, but does not look for a collision while it sends.
24-bit frames of IEC 62386-103 are not supported.

Source: IEC 62386 is not free and could not be opened. Two documents that
describe it were: [Microchip
AN1465](https://ww1.microchip.com/downloads/en/AppNotes/01465A.pdf) (frames, 7
to 22 Te, 22 Te before the next frame) and [Microchip
TB3200](https://onlinedocs.microchip.com/oxy/GUID-0CDBB4BA-5972-4F58-98B2-3F0408F3E10B-en-US-1/GUID-910C4B97-3A38-4F04-A78A-DF74EE1A3612.html),
section 1.4 (DALI-2: 5.5 to 10.5 ms, a rising edge is a 1). Opened and compared
with the program and the tests on 2026-12-26. The programs agree with both. They
were first written from general knowledge of IEC 62386-101 and -102.

**What the host has to do, and by when.** The gear has to write its answer within 222
ticks (5.8 ms) after the RX word of the frame. Later it must not write it. A word that
comes after that and before the end of the next frame is dropped, as it should be. But a
word that comes in the 5.8 ms after the next frame goes out as the answer to that frame,
and nothing tells the host. So look for a newer RX word before every answer, and answer
only the newest one. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
