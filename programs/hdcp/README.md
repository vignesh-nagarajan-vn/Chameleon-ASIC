# HDCP messages on the DDC bus

Public draw #19, group (b): messages on I2C at address 0x3A. No new program words.

| Role | Program |
| --- | --- |
| Source (player) | `programs/i2c_controller/i2c_transfer.cham` |
| Sink (display) | `programs/i2c_target/i2c_target.cham`, with the registers in host software |

The test moves the registers of HDCP 1.4 (Bksv, An, Aksv, Bstatus) and the messages of
HDCP 2.2 (version, RxStatus, Write_Message, Read_Message). All keys and numbers are
random. No cryptography and no key material is part of this.

Source: [HDCP 1.4
specification](https://www.digital-cp.com/sites/default/files/specifications/HDCP%20Specification%20Rev1_4_Secure.pdf),
section 2.6. Opened and compared on 2026-12-25. The FAST bit in Bcaps was missing at 400
kHz. It is set now. The 2.2 part agrees with [HDCP 2.2 on
HDMI](https://www.digital-cp.com/sites/default/files/specifications/HDCP%20on%20HDMI%20Specification%20Rev2_2_Final1.pdf),
section 2.14.

Limits: messages are cut to a few bytes to save simulation time.
