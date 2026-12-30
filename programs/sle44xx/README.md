# sle44xx

Siemens SLE 4432 / SLE 4442 synchronous memory card, reader. Sealed list #29;
decoder `sle44xx`.

Pins and configuration: CLK engine pin 0, I/O engine pin 1 (open drain, needs a
pull-up and a bidirectional chip pin), RST engine pin 2. I/O is also engine
input 1. `DIV` 37.5 (0x2580) gives a tick of 2.5 us and CLK at 50 kHz, the
card's maximum. A larger `DIV` is slower; the card allows down to 7 kHz.
`OUT_BASE` 1, `IN_BASE` 1, `SIDE_BASE` 0, the rest are defaults. On engine 1
the three pins are `uio[0]`, `uio[1]` and `uio[2]`.

Host words, one or two per operation:

| Word | Bits | Meaning |
|---|---|---|
| 1 | 15:0 | Number of bytes to read |
| 1 | 16 | Reset with answer-to-reset. There is no word 2 |
| 1 | 17 | With bit 16: break afterwards |
| 2 | 7:0, 15:8, 23:16 | Control, address and data byte of the command |
| 2 | 24 | Break after reading, to leave a read before the end of the memory |

Replies: one word per byte read. A command with 0 bytes to read is a write or a
compare. The program then clocks the card until it releases I/O and replies
with the number of clocks. 8 or fewer means that the card refused (data sheet
section 2.7), 0 means that it did not end within 65535 clocks.

Examples: `0x10004` reads the 4 bytes of the answer-to-reset. `4, 0x31` reads
the security memory. `0, 0x5A8138` writes 0x5A to address 0x81.

Tested, in [test_sle44xx_chip.py](../../test/test_sle44xx_chip.py), against a
card model written from the data sheet (Siemens, 07.95), which checks the AC
times on every edge. At the real 50 kHz: the answer-to-reset, whole and cut
short by a break. At 8 times that rate, with every time divided by 8: the
verification of the security code, a write, and reads of all three memories.
sigrok reads every command, address and byte. Negative control: a wrong code is
refused and reported, a card that stays busy gives no reply, and flipped I/O
bits change what sigrok reads.

ISA features used: side-set clock, `OUT pindirs` for open drain, `JMP !pin`.

At the stop I/O is let go 7.5 us before CLK falls. The card wants to see it high
for 4 us, and the rest is for a slow wire ([slow wires](../../docs/slow-wires.md)).

Limits: the card side is not built. If the host does not read the replies, CLK
stops low, below the 7 kHz minimum. A real write takes 2.5 to 5 ms; the model
is busy for 12 clocks. Power-on and card detection are left to the host.

Source: Siemens data sheet SLE 4432 / SLE 4442, 07.95, opened in this session as
text. Its timing figures did not come through, so the place of the first data
bit after a stop condition follows the text (sections 2.2.2 and 2.3.1).
