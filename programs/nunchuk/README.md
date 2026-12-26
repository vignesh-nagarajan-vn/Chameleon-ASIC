# Nintendo Wii Nunchuk

Public draw #57, group (b), I2C. No new program words.

| Role | Program |
| --- | --- |
| Console | `programs/i2c_controller/i2c_transfer.cham`, 400 kHz |
| Nunchuk | `programs/i2c_target/i2c_target.cham` at address 0x52 |

The console sends the start sequence 0x40 0x00, writes the register address and reads 6
bytes. After this sequence the bytes are scrambled and the host puts them right.

Source: there is no public standard. The format is known from hobby projects.

Limits: sigrok does not unscramble, so the test compares its line with the scrambled
bytes. It reads the second report of a recording from the wrong register, because it does
not go back to register 0. So each report has a recording of its own.
