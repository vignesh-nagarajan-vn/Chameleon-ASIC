# AVR in-system programming

Public draw #16, group (b): commands of 4 bytes on SPI. No new program words, the
programmer is `programs/spi_controller/spi_stream.cham`. Its CS_N is the RESET_N pin of
the AVR, so one frame is one programming session.

The host words are programming enable, signature, fuse and lock bits, chip erase, load
and write a flash page, and read back. The model echoes each byte in the next one, as
the data sheet says.

Source: Atmel ATmega48/88/168 data sheet, serial programming instruction set, known
from general use. Not opened in this session.

Limits: programmer role only. No EEPROM commands. The model has no write time.
