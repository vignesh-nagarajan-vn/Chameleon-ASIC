# TCA6408A I/O expander

Public draw #74, group (b), I2C. No new program words.

| Role | Program |
| --- | --- |
| Host | `programs/i2c_controller/i2c_transfer.cham`, 400 kHz |
| Expander | `programs/i2c_target/i2c_target.cham` at address 0x20 or 0x21 |

The host sets outputs, polarity and direction and reads the inputs. As the expander the
chip has the registers in host software.

Source: [TI TCA6408A data sheet](https://www.ti.com/lit/ds/symlink/tca6408a.pdf), 8.5
and 8.6. Opened and compared on 2026-12-25. The polarity register inverts inputs only.
The model inverted all pins. It is fixed.

Limits: in the expander role the eight lines are not pins of the chip in the test, and
there is no interrupt output.
