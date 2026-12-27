# t55xx

Atmel T55xx RFID reader-to-tag commands (T5557, ATA5577, fixed bit length), reader and tag. Sealed list #26; decoder `t55xx`.

A command is coded in gaps of the 125 kHz field. The field-on time between two gaps is the bit.

Pins and configuration, reader: engine pin 0 is the coil drive, a 125 kHz square wave that stops for each gap. One tick is half a field clock: `DIV` 60 slots (`0x3C00`). `OUT_RIGHT = 0`, `AUTOPULL = 1`, `PULL_BITS = 32`. The field stays on while the engine waits, because it powers the tag.

Pins and configuration, tag: engine input 0 is the field as a square wave (the limited coil signal). The program counts its clocks, as a tag does. One tick is a quarter of a field clock: `DIV` 30 slots (`0x1E00`). `IN_RIGHT = 0`, `AUTOPUSH = 1`, `PUSH_BITS = 32`.

| Time in field clocks | Reader sends | Tag accepts |
|---|---|---|
| Start gap | 30 | 3 and more |
| Write gap | 10 | 3 and more |
| Field on, 0 | 24 | 16 to 32 |
| Field on, 1 | 54 | 48 to 64 |
| End of command | set by the host | more than 64 |

Host words, reader: first bits 31:16 number of bits minus 1 and bits 15:0 field clocks minus 1 that the field stays on after the command (more than 64, about 700 while the tag programs). Then the command bits, first bit in bit 31. The host builds the command: opcode, password if used, lock bit, data, block address.

Host words, tag: the command bits in words of 32, first bit highest, the last word right-aligned. Then one word with the number of bits in bits 7:0. Bit 8 is set when a field-on time was no legal bit. The tag then ignores the field until it has been on for 64 clocks.

Tested: reader at 60 times and tag at 30 times the nominal rate, with the sample rate given to sigrok scaled the same way. The reader sends a configuration write, a reset and a write with password and lock bit from a full FIFO. Every carrier cycle, gap and field-on time is checked. sigrok's `t55xx`, with its shortest write gap set to 8 field clocks, checks opcode, password, lock, data, address and the configuration fields. The tag reads the same kinds of commands from a reader model at nominal times and at the corners of the table. Negative controls: a longer field-on time and a filled gap in the reader's waveform, and a 40 clock field-on time sent to the tag. All in [test_t55xx_chip.py](../../test/test_t55xx_chip.py).

ISA features used: side-set carrier in every instruction, `wait edge` with timeout, autopull and autopush, a counter in memory.

Limits: the downlink only. The tag does not answer by load modulation and does not execute commands. The coil needs an outside driver, and the tag input an outside limiter. The tag host must read the RX FIFO at least every 32 bits. The chip tests do not run at the nominal rate. One write ran [at the real rate](../../docs/real-rate.md) outside them.

Source: Microchip ATA5577C data sheet DS70005357B, tables 4-4 and 4-5, normal downlink mode, in field clocks: start gap 8 to 50, write gap 8 to 20 (typical 10), 16 to 32 for a 0, 48 to 64 for a 1, and more than 64 ends the command. The program was first written from a search extract of the T5557 data sheet (write gap 8 to 30, nominal 24 and 54), which was not opened. Its first write gap of 24 was too long for the ATA5577C. The reader's times are inside both sets of limits. sigrok's default minimum of 20 for the write gap is above the typical gap of the data sheet, so the test sets it to 8.
