# PJON

Public draw #62, group (b), on PJDL. No new program words.

| Role | Program |
| --- | --- |
| Sender | `programs/pjdl/pjdl_send.cham` |
| Receiver | `programs/pjdl/pjdl_receive.cham`, with the answer |

The host builds the packets: receiver, header, length, CRC8, sender, port, packet number,
data and CRC8 or CRC32. In the test one engine sends and the other one receives and sends
the ACK in the time that PJDL allows.

Source: [PJON protocol specification
4.0](https://raw.githubusercontent.com/gioblu/PJON/master/specification/PJON-protocol-specification-v4.0.md),
header, CRC, packet transmission. Opened and compared on 2026-12-25. Header bits, CRC8,
CRC32 and the 15 byte limit agree with it. It has no picture of a packet with a port and
a packet number together. That order is the decoder's.

Limits: the test runs 5 times faster than the standard, to keep the simulation short.
The link at its real rate is in the test of PJDL. The bus ID and the 16-bit length are not
tested.
