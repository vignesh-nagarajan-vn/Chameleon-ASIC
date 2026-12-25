# AD7910 and AD7920 ADCs

Public draw #49, group (b). New words: `ad79x0_adc.cham`.

A conversion is 16 clocks with 4 zeros and 12 bits. A frame of 8 clocks switches the
converter off, and the next frame wakes it up. `spi_stream` makes a pause between bytes
and releases CS late. The decoder does not accept that as a complete conversion, so this
program sends all clocks in one run.

Source: AD7910/AD7920 data sheet, known from general use. Not opened in this session.

Limits: 2.5 MHz in the test, the data sheet allows 20 MHz. SCLK rests low, in the data
sheet it rests high. Host role only.
