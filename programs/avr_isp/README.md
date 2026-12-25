# AVR in-system programming

Public draw #16, group (b): commands of 4 bytes on SPI. No new program words, the
programmer is `programs/spi_controller/spi_stream.cham`. Its CS_N is the RESET_N pin of
the AVR, so one frame is one programming session.

The host words are programming enable, signature, fuse and lock bits, chip erase, load
and write a flash page, and read back. The model echoes each byte in the next one, as
the data sheet says.

Source: [Atmel ATmega48/88/168 data sheet
2545](https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-2545-8-bit-AVR-Microcontroller-ATmega48-88-168_Datasheet.pdf),
section 32.8, table 32-18. Opened and compared on 2026-12-25. The instructions agree
with it. The low fuse of the model had a value that does not fit the part. It is now
0xE2.

Limits: programmer role only. No EEPROM commands. The model has no write time.
