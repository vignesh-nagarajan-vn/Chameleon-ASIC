# LFAST (NXP)

Public draw #17, group (a), in the 5 Mbit/s mode of the standard.

| Role | Program |
| --- | --- |
| Sender | `lfast_tx.cham`, lane 0 |
| Receiver | `lfast_rx.cham`, lane 1 |

All words are new. Frames of any payload size come from memory, because a 32-bit word
lasts 6.4 us and the host needs about 12 us to write one. The lane of the receiver
finds the 16-bit sync pattern and the bit clock.

The standard asks for at least one 0 between two frames. For a sender the host puts it
into the words: if the last word is full, one word of zeros comes after it. The receiver
needs no more than that one 0.

Source: [Infineon TC3xx user's manual, part
2](https://www.infineon.com/assets/row/public/documents/10/44/infineon-aurix-tc3xx-part2-usermanual-en.pdf),
35.7 (HSCT), tables 316 to 318. Opened and compared on 2026-12-25. The program and the
test agree with it.

Limits: the 320 Mbit/s mode is far out of reach, the chip has a 60 MHz clock. LVDS
levels need a transceiver. The RX ring has 128 bytes.

Decoder weakness: sigrok loses bytes when the line has no edge for more than about a
byte (PING with CTS 0, or two 0x00 bytes in a row). The standard allows such data. The
test checks PING in the chip's receiver and only its header in the decoder.
