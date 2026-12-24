# pocsag

POCSAG pager transmitter (ITU-R M.584, Radiopaging Code No. 1) at 1200 and 2400 bit/s. The chip makes the preamble, the synchronisation code words, the batches with their idle code words, and all check bits. Not on the sealed list. Judged by multimon-ng, not by sigrok.

**There is no radio.** The chip makes the baseband signal, in simulation. A pager needs an FSK transmitter behind the pin.

## Pins

- **Data:** `line_p` of lane 0. 1 is the lower frequency (-4.5 kHz), 0 the higher one. The idle level is 1.
- **Transmitter key:** engine pin 0, 1 from just before the preamble to the end of the last bit.

## Settings

- **Lane 0:** `LDIV` = 60e6 / bit rate x 256, for example 50000.0 (`0xC35000`) at 1200 bit/s. `LCFG5` has the CRC width 10, `LCFG1` the polynomial 0x369 left-aligned (`0xDA400000`). Init and final XOR are 0.
- **Engine:** `OUT_RIGHT` 1, all else at reset values. `DIV` does not set the bit rate. 1.0 (`0x100`) works at every rate.

## Host Words

One word for each code word:

| Bits | Meaning |
|---|---|
| 31:11 | The 21 information bits, bit 1 of the standard first. An address word is 0, the upper 18 address bits and 2 function bits. A message word is 1 and 20 message bits |
| 3 | 1 for an address word |
| 2:0 | The lower 3 bits of the address, which are its frame |

Example: address 1234567, function 3 is `0x4B5A180F`. An address word waits for its frame, and the chip fills the time with idle code words. Text goes in 7-bit characters, lowest bit first, digits in 4 bits, lowest bit first. `page()` in [test_cross_pocsag_chip.py](../../test/test_cross_pocsag_chip.py) builds the words.

## Who Computes What

- **The lane** sends the bits with its own clock and makes the ten check bits of the BCH(31,21) code. This is a CRC of width 10 with the generator x^10 + x^9 + x^8 + x^6 + x^5 + x^3 + 1.
- **The lane cannot** make the last bit, even parity over all 31 bits. A CRC does not cover its own check bits, and the TX CRC cannot be read back.
- **The engine** makes the parity bit. The code is linear, so the bit is the parity of the 21 information bits under a fixed mask, `0x1CE299`.
- **The host** computes no check bits. It packs characters into 20-bit groups.

ISA features used: `out lane`, `lane crc emit`, `ld` and `st`, `mov ::` to reverse the bits.

## Tested in Simulation

- **multimon-ng**, at the real rates ([pocsag_multimon.py](../../test/judges/pocsag_multimon.py)): two random pages at 1200 bit/s and three at 2400 bit/s, text and digits. It must print the address, function and text. Controls: a wrong bit in the lane's polynomial, and one wrong word in the program, with the judge's error correction off.
- **Chip test**, 1000 times faster than 1200 bit/s ([test_cross_pocsag_chip.py](../../test/test_cross_pocsag_chip.py)): a page that multimon-ng has read, code word by code word. Two random pages in a row, a page that fills its batch, and a second transmission. The receiver in the test checks each code word, each frame and each edge. Two controls must fail.

## Limits

- Transmit only.
- Not at 512 bit/s, the oldest rate of the standard. The divider of a lane has 16 bits before the point, so 916 bit/s is its slowest rate. A program without a lane could do it.
- A word that is late by more than about one code word (13 ms at 2400 bit/s) lets an idle code word into the message, and a pager ends the message there. The FIFO holds two words, so the host has about 27 ms.
- After the last word of a batch the chip stops if the FIFO is empty. If the host still has words, they start a new transmission with a new preamble.
- The first word of a transmission must be an address word.
- multimon-ng corrects up to two wrong bits in a code word by default. The controls and one page run with this off.

Source: ITU-R M.584 was not opened. The format is from general knowledge, and multimon-ng agreed with it.
