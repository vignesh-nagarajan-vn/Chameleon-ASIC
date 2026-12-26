# ATSHA204A authentication device

Public draw #55, group (b), I2C. No new program words, the host is
`programs/i2c_controller/i2c_transfer.cham`.

The wake-up token is a write to address 0 at 100 kHz: it holds SDA low for 80 us. Then the
same program runs at 800 kHz with commands and answers, with CRC. The host asks again
until the device answers. The test reads the serial number and checks the answer of the
MAC command against its own SHA-256.

Source: [Microchip ATSHA204A data sheet
DS40002025A](https://ww1.microchip.com/downloads/en/DeviceDoc/ATSHA204A-Data-Sheet-40002025A.pdf),
6.1, 8.5.1 and the MAC command. Opened and compared on 2026-12-25. The packets, the CRC
and the order of the hashed fields agree with it.

Limits: host role only. The hash is host software. After the wake-up token
a real device needs 2.5 ms (tWHI), and the commands take longer than in the model. The test
waits 0.1 ms to keep the simulation short.
