# PJON

Public draw #62, group (b), on PJDL. No new program words.

| Role | Program |
| --- | --- |
| Sender | `programs/pjdl/pjdl_send.cham` |
| Receiver | `programs/pjdl/pjdl_receive.cham`, with the answer |

The host builds the packets: receiver, header, length, CRC8, sender, port, packet number,
data and CRC8 or CRC32. In the test one engine sends and the other one receives and sends
the ACK in the time that PJDL allows.

Source: PJON 13 protocol specification, known from general use. Not opened in this
session.

Limits: the test runs 5 times faster than the standard, to keep the simulation short.
The link at its real rate is in the test of PJDL. The bus ID and the 16-bit length are not
tested.
