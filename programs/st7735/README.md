# ST7735 display

Public draw #63, group (b). New words: `st7735_write.cham`, SPI with a D/C line that
changes between bytes.

The test starts the display, sets a window and writes pixels. A model of the controller
checks the setup times and keeps the picture.

Source: Sitronix ST7735 data sheet, known from general use. Not opened in this session.

Limits: writes only. 7.5 MHz between bits at most, but the host sends one word per byte,
so the rate for pixels is the rate of the host SPI.
