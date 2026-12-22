# t55xx

Atmel T55xx RFID reader-to-tag commands (T5557, ATA5577, fixed bit length), reader and tag. Sealed list #26; decoder `t55xx`.

A command is coded in gaps of the 125 kHz field. The field-on time between two gaps is the bit.

Pins and configuration, reader: engine pin 0 is the coil drive, a 125 kHz square wave that stops for each gap. One tick is half a field clock: `DIV` 60 slots (`0x3C00`). `OUT_RIGHT = 0`, `AUTOPULL = 1`, `PULL_BITS = 32`. The field stays on while the engine waits, because it powers the tag.

Pins and configuration, tag: engine input 0 is the field as a square wave (the limited coil signal). The program counts its clocks, as a tag does. One tick is a quarter of a field clock: `DIV` 30 slots (`0x1E00`). `IN_RIGHT = 0`, `AUTOPUSH = 1`, `PUSH_BITS = 32`.

| Time in field clocks | Reader sends | Tag accepts |
|---|---|---|
| Start gap | 30 | 3 and more |
| Write gap | 24 | 3 and more |
| Field on, 0 | 24 | 16 to 31 |
| Field on, 1 | 54 | 48 to 63 |
| End of command | set by the host | more than 64 |

Host words, reader: first bits 31:16 number of bits minus 1 and bits 15:0 field clocks minus 1 that the field stays on after the command (more than 64, about 700 while the tag programs). Then the command bits, first bit in bit 31. The host builds the command: opcode, password if used, lock bit, data, block address.

Host words, tag: the command bits in words of 32, first bit highest, the last word right-aligned. Then one word with the number of bits in bits 7:0. Bit 8 is set when a field-on time was no legal bit. The tag then ignores the field until it has been on for 64 clocks.

Tested: reader at 60 times and tag at 30 times the nominal rate, with the sample rate given to sigrok scaled the same way. The reader sends a configuration write, a reset and a write with password and lock bit from a full FIFO. Every carrier cycle, gap and field-on time is checked. sigrok's `t55xx` checks opcode, password, lock, data, address and the configuration fields. The tag reads the same kinds of commands from a reader model at nominal times and at the corners of the table. Negative controls: a longer field-on time and a filled gap in the reader's waveform, and a 40 clock field-on time sent to the tag. All in [test_t55xx_chip.py](../../test/test_t55xx_chip.py).

ISA features used: side-set carrier in every instruction, `wait edge` with timeout, autopull and autopush, a counter in memory.

Limits: the downlink only. The tag does not answer by load modulation and does not execute commands. The coil needs an outside driver, and the tag input an outside limiter. The tag host must read the RX FIFO at least every 32 bits. The nominal rate was not simulated: a 38-bit write takes about 19 ms.

Source: general knowledge of the T5557 and a search extract of its datasheet, which gave the ranges in field clocks (start gap 10 to 50, write gap 8 to 30, 0 is 16 to 31, 1 is 48 to 63) and the nominal 24 and 54. The datasheet itself was not opened in this session, nor that of the ATA5577. The write gap of 24 was chosen above the sigrok decoder's default minimum of 20.
