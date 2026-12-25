# ATSHA204A authentication device

Public draw #55, group (b), I2C. No new program words, the host is
`programs/i2c_controller/i2c_transfer.cham`.

The wake-up token is a write to address 0 at 100 kHz: it holds SDA low for 80 us. Then the
same program runs at 800 kHz with commands and answers, with CRC. The host asks again
until the device answers. The test reads the serial number and checks the answer of the
MAC command against its own SHA-256.

Source: Microchip ATSHA204A data sheet, known from general use. Not opened in this
session.

Limits: host role only. The hash is host software. The model of the device is from memory
too: a mistake in the order of the hashed fields would be in both.
