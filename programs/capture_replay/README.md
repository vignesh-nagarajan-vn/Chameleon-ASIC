# capture_replay

Capture and replay in firmware, with the v1.4 memory instructions `ST` and
`LD` (isa.md 4.7, architecture.md section 7). One engine samples a pin bus
into the shared program memory; another engine, or the same one later, plays
the samples back out at the same spacing. It replaces the capture unit cut
from v1.

## capture.cham

Stores four 8-pin samples per word, one sample every 4 ticks: three
`in pins, 8 [3]`, one `in pins, 8`, then `st isr, [y++]` (two ticks) and the
loop jump fill the fourth sample period exactly. At `DIV = 0x100` that is one
sample every 16 chip clocks (3.75 M samples per second). The first sample of a
word is in bits 31:24.

Configure `IN_BASE` (the first pin sampled), `IN_RIGHT = 0`,
`OUT_RIGHT = 0`, and `PULL_BITS = 32`. Write one TX word,
`(words - 1) << 16 | buffer address`. The capture starts when engine input 0
reads low (for a UART, the first start bit), stores `words` words, raises IRQ
code 1 and halts. The host then reads the buffer through the program memory
window.

The trigger is looked at once a tick, so a low shorter than one tick (4 clocks
at `DIV` 1.0) can be missed. The first sample comes within one sample period of
the trigger.

## replay.cham

Loads each word with `ld osr, [y++]` and plays its four samples with
`out pins, 8`, with the same 4-tick spacing. Configure `OUT_BASE` (the
first pin driven), `OUT_RIGHT = 0`, and `PULL_BITS = 32`. Write two TX
words: `(words - 1) << 16 | buffer address`, then the levels to hold before
the first sample in bits 31:24 (`0xFF` for an idle-high UART). It drives all
8 engine pins from `OUT_BASE`, raises IRQ code 1 when done and halts; the
pins keep the last sample. The program does not turn on the output enables of its
pins. That does not matter on `uo_out`. On `uio` pins, use the constant 1 (source
63) as `oe_src`.

## Limits

- The buffer is whatever program memory the loaded programs leave free. The
  chip test uses 96 words at `0x200` (384 samples, 6144 clocks at `DIV` 1.0).
  The host must keep programs and the buffer apart.
- Edges are quantized to the sample period, so a replayed edge can move by up
  to one sample period (16 clocks at `DIV` 1.0). Capture faster signals with a
  smaller `DIV` only where the 4-tick period still resolves them.
- The trigger is fixed to engine input 0 reading low. Other triggers (a
  pattern, an edge, an event flag from a sniffer engine) need a changed
  `wait` line.
- Only levels are stored, not time stamps, so long idle gaps use buffer space.
  The change-only mode of architecture.md section 7 is not built yet.

## Tests

[test_capture_replay_chip.py](../../test/test_capture_replay_chip.py)
captures a 1 Mbaud UART burst (`Chameleon`) on `ui_in[0]` with engine 2
and replays it with engine 0 on `uo_out[0]`. sigrok's `uart` decoder reads
the same bytes from the original line, from the stored samples and from the
replayed line, and every replayed sample lasts exactly 16 clocks. The
negative control inverts one stored word: the replay must change, and sigrok
must decode a different first byte and the same other bytes. Model tests:
[tools/tests/test_capture_replay.py](../../tools/tests/test_capture_replay.py).

**What the host has to do, and by when.** Write both words of `replay.cham` before the
engine starts. After a reset its pins are 0, and they stay 0 until the second word
comes. If that is later than 11 clocks (0.18 us at `DIV` 1.0) after the first one was
taken, they are 0 for as long as it takes. A UART receiver reads this as a byte with a
framing error. Also with both words there, the pins are 0 from the reset to the first
instructions of the program. So let the receiver listen, or route the pins, only after
that. Found by [formal/ontime](../../formal/ontime/README.md#what-it-found).
