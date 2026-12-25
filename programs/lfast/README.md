# LFAST (NXP)

Public draw #17, group (a), in the 5 Mbit/s mode of the standard.

| Role | Program |
| --- | --- |
| Sender | `lfast_tx.cham`, lane 0 |
| Receiver | `lfast_rx.cham`, lane 1 |

All words are new. Frames of any payload size come from memory, because a 32-bit word
lasts 6.4 us and the host needs about 12 us to write one. The lane of the receiver
finds the 16-bit sync pattern and the bit clock.

Source: the LFAST chapter of the NXP MPC5777 and Infineon TC27x manuals (as HSCT),
known from general use. Not opened in this session.

Limits: the 320 Mbit/s mode is far out of reach, the chip has a 60 MHz clock. LVDS
levels need a transceiver. The RX ring has 128 bytes.

Decoder weakness: sigrok loses bytes when the line has no edge for more than about a
byte (PING with CTS 0, or two 0x00 bytes in a row). The standard allows such data. The
test checks PING in the chip's receiver and only its header in the decoder.
