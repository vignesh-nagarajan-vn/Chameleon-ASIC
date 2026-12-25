# MEMSIC MXC6225XU orientation sensor

Public draw #28, group (b): registers on I2C at address 0x15. No new program words, the
controller is `programs/i2c_controller/i2c_transfer.cham`.

The host reads XOUT, YOUT and STATUS in one burst and writes DETECTION.

Source: [MEMSIC MXC6225XU data
sheet](https://hands.com/~lkcl/eoma/kde_tablet/MXC6225XU.pdf), user register summary.
Opened and compared on 2026-12-25. The register DETECTION is at 4. The test had it at 3,
as the decoder has. The test now writes register 4 and checks it with the model, because
the decoder stops with a Python error there.

Limits: controller role only. `programs/eeprom24xx/eeprom24xx.cham` can play a register
device, but it was not tried here. sigrok shows XOUT and YOUT without the sign; the data
sheet has two's complement.
