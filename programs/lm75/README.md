# LM75 temperature sensor

Public draw #72, group (b), I2C at 400 kHz. No new program words.

| Role | Program |
| --- | --- |
| Host | `programs/i2c_controller/i2c_transfer.cham` |
| Sensor | `programs/i2c_target/i2c_target.cham` at address 0x48 to 0x4F |

The host reads the temperature, writes the configuration and the two limits, and reads
them back.

Source: [TI LM75B data sheet](https://www.ti.com/lit/ds/symlink/lm75b.pdf), register
structure and I2C interface. Opened and compared on 2026-12-25. The program and the test
agree with it.

Limits: the decoder never follows the register pointer. It reads every byte as a
temperature, also the pointer itself. So the recording for sigrok holds the reads that
send no pointer, and the test checks the rest against the model. The decoder does not
know temperatures below zero, so sigrok sees positive ones only.
