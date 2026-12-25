# HDCP messages on the DDC bus

Public draw #19, group (b): messages on I2C at address 0x3A. No new program words.

| Role | Program |
| --- | --- |
| Source (player) | `programs/i2c_controller/i2c_transfer.cham` |
| Sink (display) | `programs/i2c_target/i2c_target.cham`, with the registers in host software |

The test moves the registers of HDCP 1.4 (Bksv, An, Aksv, Bstatus) and the messages of
HDCP 2.2 (version, RxStatus, Write_Message, Read_Message). All keys and numbers are
random. No cryptography and no key material is part of this.

Source: the HDCP 1.4 and 2.2 specifications of Digital Content Protection LLC, known
from general use. Not opened in this session.

Limits: messages are cut to a few bytes to save simulation time.
