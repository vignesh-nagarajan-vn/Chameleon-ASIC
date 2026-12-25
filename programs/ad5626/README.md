# AD5626 DAC

Public draw #51, group (b). New words: `ad5626_dac.cham`.

12 bits, highest first, and a pulse on LDAC_N after CS_N is high again. The test checks
the setup and hold times and a model with an input latch and a DAC register.

Source: AD5626 data sheet, known from general use. Not opened in this session.

Limits: 3 MHz in the test. CLR_N is not driven.
