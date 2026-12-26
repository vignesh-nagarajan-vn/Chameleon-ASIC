# morse

Morse code (ITU-R M.1677-1), sender and receiver. Sealed list #5; decoder
`morse`.

Pins and configuration: one line, 1 = signal on. `morse_tx.cham` drives
engine pin 0, `morse_rx.cham` reads engine input 0. Both run on ticks of 1/24
time unit (one dot), so `DIV` = unit x 15 MHz / 24. At 20 words per minute the
unit is 60 ms and `DIV` is 37500.0 (0x927C00). The slowest `DIV` gives 105 ms,
about 11 words per minute. Shift settings are the defaults (`OUT_RIGHT` 1).
Each program carries its character table and takes about 130 words of memory.

Host words, the same in both directions:

| Word | Meaning |
|---|---|
| ASCII code, for example 0x41 | The character. The sender takes both cases, the receiver gives upper case |
| 0x20 | Word space |
| 0x8000 + code | A signal without an ASCII character. First element in bit 0, 1 = dash, then a 1 above the last element. 0x8028 is "understood" (`...-.`) |
| 0x8000 | Receiver only: more than 14 elements |

The sender makes every length of section 2 of the standard: dash 3, inside a
letter 1, between letters 3, between words 7 units. They are exact while the
host keeps the TX FIFO filled. A character without a Morse signal is not sent
and raises the interrupt with code 1. `*` is sent as the letter X, the
standard's multiplication sign.

The receiver decides half way between the lengths: a signal of 2 units or more
is a dash, a space of 2 units ends a letter, a space of 5 units ends a word.

Tested, in [test_morse_chip.py](../../test/test_morse_chip.py), with a scaled
clock divider: the sender at 33 333 times 20 words per minute, the receiver at
30 000 and 15 000 times. sigrok reads all letters, figures and punctuation marks
and two of the other signs from the sender, and the test checks the length of every signal and space. An uneven
keyer in the test (lengths up to 20 % off, two seeds) drives the receiver.
Negative control: a dot stretched to a dash changes the letter, and a signal of
2 units is reported.

ISA features used: `LD` tables, `MOV` from `status` to turn a carry into a
count, timed waits.

Limits: the receiver does not follow a changing speed. The host sets the unit.
It has no glitch filter of its own; the crossbar has one of up to 8 clocks.
Letters that arrive late from the host lengthen the space between letters.

Source: [ITU-R
M.1677-1](https://www.itu.int/dms_pubrec/itu-r/rec/m/R-REC-M.1677-1-200910-I%21%21PDF-E.pdf)
(10/2009), Annex 1, Part I, sections 1 to 3. Opened and compared with the
program and the tests on 2026-12-26. A script compared the sender's table with
section 1: every letter, figure and punctuation mark agrees. The lengths agree
with section 2. The program was first written from general knowledge and the
table in the sigrok decoder, which cites the standard.
