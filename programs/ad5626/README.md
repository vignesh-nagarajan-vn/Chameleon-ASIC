# AD5626 DAC

Public draw #51, group (b). New words: `ad5626_dac.cham`.

12 bits, highest first, and a pulse on LDAC_N after CS_N is high again. The test checks
the setup and hold times and a model with an input latch and a DAC register.

Source: [AD5626 data sheet, revision 0](https://www.farnell.com/datasheets/48092.pdf),
table 2 and table 5. Opened and compared on 2026-12-25. **The program was wrong.** CS_N
rose with SCLK low, and table 5 counts that as one more clock. A real DAC would have
taken a word shifted by one bit. SCLK is now high until CS_N is high. The model has the
rule of table 5, and the old program fails with it.

Limits: 2.5 MHz in the test, the data sheet allows 20 MHz. CLR_N is not driven.
