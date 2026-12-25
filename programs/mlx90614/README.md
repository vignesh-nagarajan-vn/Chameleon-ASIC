# Melexis MLX90614 infrared thermometer

Public draw #26, group (b): SMBus read word with PEC on I2C at address 0x5A. No new
program words, the controller is `programs/i2c_controller/i2c_transfer.cham`.

**Result: failed, because of a bug in the drawn decoder.** After the repeated start the
decoder waits for an address with the write bit and then for written data. SMBus read
word has the read bit there, and the sensor sends the data. The decoder's own source
calls this part a quick hack. So it shows nothing on a correct bus.

The chip reads both temperatures right, the PEC agrees, and the sigrok I2C decoder shows
the same bytes. The test `chip_mlx90614_decoder_fault` turns only the direction in the
list of bus events: then the drawn decoder prints the right temperatures.

Source: SMBus 2.0, section 5.5.5 (read word), and the Melexis MLX90614 data sheet, known
from general use. Not opened in this session.

Limits: controller role only. The pulse-width output of the part is not used.
