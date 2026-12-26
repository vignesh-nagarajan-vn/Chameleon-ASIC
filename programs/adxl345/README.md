# ADXL345 accelerometer

Public draw #69, group (b), on SPI mode 3. No new program words: the host is
`programs/st25r39xx_spi/spi_stream_mode1.cham` of this round, and the crossbar inverts its
clock.

The test reads the device ID, sets offset, rate, format and power, and reads the three
axes in one transfer.

Source: [ADXL345 data
sheet](https://www.sparkfun.com/datasheets/Sensors/Accelerometer/ADXL345.pdf), SPI
timing table and register definitions. Opened and compared on 2026-12-25. The program
and the test agree with it.

Limits: host role only, 1.5 MHz. The device also has an I2C interface, which the decoder
does not read. sigrok shows an offset as a number without a sign.
