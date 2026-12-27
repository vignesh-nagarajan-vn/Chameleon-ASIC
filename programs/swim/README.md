# swim

STM8 Single Wire Interface Module (SWIM), debugger side. Sealed list #24; decoder `swim`.

Pins and configuration: SWIM on engine pin 0 and engine input 0, open drain
with a pull-up. Engine only. `OUT_RIGHT` 1, `IN_RIGHT` 0, `OUT_BASE` 0,
`IN_BASE` 0, `DIV` 1.0. A tick is 66.7 ns. Both bit formats are in the program,
and event flag F0 picks one:

| | F0 | Bit | A 0 is low for | A 1 is low for |
|---|---|---|---|---|
| Low speed | 0 | 2.73 us (22 SWIM clocks) | 2.47 us | 0.27 us |
| High speed | 1 | 1.27 us (10 SWIM clocks) | 1.00 us | 0.27 us |

To change to high speed, write SWIM_CSR.HS in the target, then set F0 through
`FLAGS_SET`. A line reset clears F0. Flag F1 is used inside the program.

The engine runs whole transactions. It adds the start and parity bits, checks
every ACK, sends a refused frame again, checks the parity of each byte it reads
and answers a bad one with NACK, so the target sends it again.

Host words: bits 1:0 op, bits 15:8 N, bits 31:16 how often a refused frame is
sent again.

| Op | Action | Words that follow |
|---|---|---|
| 0 | Line reset or activation, then the target's synchronization frame | 0 for a 16 us line reset. Otherwise the activation sequence, with the 2 kHz half period in ticks (3750) |
| 1 | ROTF, read N bytes (1 to 255) | Address as `E \| H << 8 \| L << 16` |
| 2 | WOTF, write N bytes (1 to 255) | Address, then N words with one byte each |
| 3 | SRST, system reset | none |

Example: `0x00030102, 0x00807F00, 0xA0` writes 0xA0 to SWIM_CSR (0x007F80) with
up to three repeats.

Replies: the bytes read, 0 to 255, then a status word.

| Status | Meaning |
|---|---|
| 0x100 | Done |
| 0x101 | A frame was refused too often. The engine halts |
| 0x102 | No answer for 200 us. The engine halts |
| 0x400 + n | Line reset or activation done. The synchronization frame was low for 2 n ticks (n = 120 at 8 MHz) |

After 0x101 or 0x102, clear the FIFOs and start the engine again. If the
target may be in the middle of a command, send a line reset first. For a target
with a slow clock, raise `DIV` by n / 120.

Tested: both speeds at the nominal rate, in
[test_swim_chip.py](../../test/test_swim_chip.py), with a target model written
from ST's UM0470. The activation sequence runs at 6.25 times the nominal rate
(40 us in place of 250 us), because the real one takes 6 ms. The real one
also ran once, outside the chip tests ([real rate](../../docs/real-rate.md)). The tests cover
queued transactions, refused frames, a parity error, the change to high
speed, a line reset, SRST, and targets with clocks 5 % fast and 5 % slow that
answer without any gap. They measure every low pulse and bit period. sigrok
must read each command, count, address and byte. The negative controls are a
frame refused too often, a silent target, and one bit changed on the line.

A session that had not read the program tested it again in
[test_cross_swim_chip.py](../../test/test_cross_swim_chip.py): a refusal at every
frame of a write, spoiled parity in a read, a target that goes silent, and both
speeds with the target's clock 5 % off. It found no fault.

ISA features used: `LD` and `ST` for variables, event flags for modes, timed
edge waits, open drain through `OUT pindirs`.

Limits: the target role is not written. The host must drive the target's NRST
pin itself. sigrok reads every fifth clock (12 MHz), because it allows pulses of
the activation sequence to differ by two samples only.

Source: ST UM0470 Rev 4. The program was first written from general knowledge,
then the manual was opened in the same session and checked for the activation
sequence, the synchronization frame, the low speed bit format and its
threshold, NACK rules and the line reset. The copy came from a third-party
site, not from st.com.
