# ST7735 display

Public draw #63, group (b). New words: `st7735_write.cham`, SPI with a D/C line that
changes between bytes.

The test starts the display, sets a window and writes pixels. A model of the controller
checks the setup times and keeps the picture.

Source: [Sitronix ST7735R data sheet
0.2](https://cdn-shop.adafruit.com/datasheets/ST7735R_V0.2.pdf), 8.4 (serial timing),
9.4 and 10.1. Opened and compared on 2026-12-25. The format, the commands and the clock
agree with it. After SLPOUT a real display needs 120 ms before the next command. The
test does not wait.

Limits: writes only. 7.5 MHz between bits at most, but the host sends one word per byte,
so the rate for pixels is the rate of the host SPI.
