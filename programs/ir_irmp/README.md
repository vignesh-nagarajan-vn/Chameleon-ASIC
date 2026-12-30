# ir_irmp

SAMSUNG infrared remote frame (demodulated), transmitter and receiver. Public draw #37, group (a); decoder `ir_irmp`.

`ir_irmp` is not one protocol. It is sigrok's door to IRMP, a library that recognizes many infrared protocols. The rules of the draw say what to build: the first protocol in the library's list that has no program here. The list ([irmpprotocols.h](https://github.com/sigrokproject/libsigrokdecode/blob/71f451443029322d57376214c330b518efd84f88/irmp/irmpprotocols.h)) starts with SIRCS and NEC, which have programs ([ir_sirc](../ir_sirc), [ir_nec](../ir_nec)). Number 3 is SAMSUNG.

**This one was finished five days after the others,** on 2026-12-30. It was left open at first, because the Python package of sigrok's decoders does not have the library. The library's source is a part of libsigrokdecode. [scripts/irmp.sh](../../scripts/irmp.sh) fetches it at a fixed commit, builds it and leaves it outside the repository. It is GPL version 2 or later, and unchanged.

Pins and configuration: the line idles high and a mark is low, as an infrared receiver module gives it. `samsung_tx.cham` drives engine pin 0. `samsung_rx.cham` reads engine input 0. Both use `OUT_RIGHT = 1`, `IN_RIGHT = 1` and one tick of 25 us: `DIV` = 375 slots (`0x017700`) at 60 MHz.

| Part of the frame | Mark | Space |
|---|---|---|
| Start | 4.5 ms | 4.5 ms |
| Address, 16 bits, LSB first | 0.55 ms | 0.5 ms for a 0, 1.5 ms for a 1 |
| Sync bit | 0.55 ms | 4.5 ms |
| ID, 4 bits, then command, 8 bits, then the command inverted | as the address | as the address |
| Stop | 0.55 ms | 25 ms or more |

Host words: bits 15:0 are the address, 19:16 the ID, 27:20 the command. The transmitter makes the inverted command and the pause. To repeat a frame, queue its word again. The receiver adds a status in 31:28.

| Status | Meaning |
|---|---|
| 0 | Frame |
| 8 | Frame whose inverted command does not match |
| 4 | Timing error after a start mark, or a signal within 5 ms after the stop mark, other bits 0 |

Tested: at 250 times the nominal rate (`DIV` 384), with the sample rate given to sigrok scaled the same way. Four frames queued back to back, among them the shortest and the longest. Every mark and space is within one tick of the table. The receiver reads senders 5% fast and 5% slow with marks 0.1 ms too long or too short, and a frame after noise. IRMP reads the address, the ID and the command of every frame, on both sides. Negative controls: a wrong inverted command, a frame that breaks off, a frame without the sync space, one with a bit too many, and the chip's own waveform with one bit changed. All in [test_ir_irmp_chip.py](../../test/test_ir_irmp_chip.py).

ISA features used: `wait ticks`, `call` and `ret` for the bits, timed waits as windows for the pulse width, `mov` invert.

Limits: no 38 kHz carrier, only the demodulated line. The chip tests do not run at the nominal rate, because one frame takes 60 ms. The receiver drops a word and sets `RX_OVERFLOW` if the host leaves two unread.

Decoder note: when the library has read all bits and the inverted command is wrong, it says that it has no data. The decoder does not look at that. It stops with an error, or shows the frame before again. The test takes this for a refusal, and it decodes each bad line alone.

Source: the table of times and the order of the bits come from IRMP itself, so the document and the judge are the same. No document of the maker was found. A frame that IRMP and this program both have wrong would pass.
