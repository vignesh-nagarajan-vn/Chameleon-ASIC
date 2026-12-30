| Program | Bus | Fastest `DIV` | Clock or bit rate | What breaks first | Line of the program |
|---|---|---|---|---|---|
| `ad5626_dac` |  | 1 | 2.5 MHz | nothing: `DIV` cannot be less than 1 |  |
| `cec_tx` |  | 2150 | 0.436 kHz | length of a bit, or a pause of 5 bits: 4299933 ns, limit 4300000 | 21: `out y, 1 side 0 [2]` |
| `dmx512_tx` |  | 14.75 | 254 kHz | bit time 3.92 to 4.08 us, or a break of 92 us: 3867 ns, limit 3920 | 33: `out pins, 1 [2]` |
| `i2c_controller` | Standard-mode | 60 | 41.7 kHz | tHD;STA, hold after START: 3933 ns, limit 4000 | 12: `set pindirs, 1, 1` |
| `i2c_controller` | Fast-mode | 9 | 278 kHz | tHD;STA, hold after START: 533 ns, limit 600 | 12: `set pindirs, 1, 1` |
| `i2c_controller` | Fast-mode Plus | 4 | 625 kHz | tHD;STA, hold after START: 200 ns, limit 260 | 12: `set pindirs, 1, 1` |
| `i2c_transfer` | Standard-mode | 20 | 93.8 kHz | tHD;STA, hold after START: 3933 ns, limit 4000 | 22: `set pindirs, 1, 1` |
| `i2c_transfer` | Fast-mode | 6 | 312 kHz | tSU;DAT, data set-up, released line: 33 ns, limit 100 | 16: `set pindirs, 1, 0` |
| `i2c_transfer` | Fast-mode Plus | 3 | 625 kHz | tSU;DAT, data set-up, released line: 0 ns, limit 50 | 16: `set pindirs, 1, 0` |
| `jtag` |  | 1 | 3.75 MHz | nothing: `DIV` cannot be less than 1 |  |
| `mdio_sta` |  | 1 | 2.5 MHz | nothing: `DIV` cannot be less than 1 |  |
| `microwire_controller` |  | 1 | 1 MHz | nothing: `DIV` cannot be less than 1 |  |
| `nes_console` |  | 1 | 1.25 MHz | nothing: `DIV` cannot be less than 1 |  |
| `onewire_controller` | standard speed | 14.3438 | 12.9 kHz | tW1L, tW0L and tRSTL, low time: 479867 ns, limit 480000 | 40: `set pindirs, 1, 0` |
| `onewire_controller` | overdrive | 1.76562 | 105 kHz | tREC, recovery: 1933 ns, limit 2000 | 62: `set pindirs, 1, 1 [8]` |
| `ps2_device` |  | 56.25 | 15.7 kHz | T3, clock low: 29933 ns, limit 30000 | 51: `set pindirs, 1, 0 [1]` |
| `spi_3wire` |  | 3.75 | 1 MHz | fSCLK, clock frequency: 933 ns, limit 1000 | 20: `set pins, 1, 1` |
| `spi_controller` |  | 2 | 2.5 MHz | THI, clock high: 67 ns, limit 100 | 14: `jmp x--, bitloop side 0` |
| `spi_stream` |  | 2 | 2.5 MHz | THI, clock high: 67 ns, limit 100 | 17: `jmp y--, bit side 0` |
| `st7735_write` |  | 1 | 7.5 MHz | nothing: `DIV` cannot be less than 1 |  |
| `swd` |  | 1 | 3.75 MHz | nothing: `DIV` cannot be less than 1 |  |
| `tlc5620_controller` |  | 3.75 | 1 MHz | CLK frequency: 933 ns, limit 1000 | 28: `jmp x--, bitloop        side 0 [1]` |
| `uart_tx` |  | 1 | 7.5 MHz | nothing: `DIV` cannot be less than 1 |  |
| `ws2812` | high times and period | 1.42969 | 1.07 MHz | T0H and T1H, high time: 600 ns, limit 550 | 14: `out x, 1        side 0 [2]` |
| `ws2812` | all four times | 1.66797 | 938 kHz | T0L and T1L, low time, or the reset: 267 ns, limit 300 | 15: `jmp !x, zero    side 1 [2]` |
| `ws2812_framebuffer` | high times and period | 1.42969 | 1.07 MHz | T0H and T1H, high time: 600 ns, limit 550 | 33: `out y, 1                   side 0 [1]` |
| `ws2812_framebuffer` | all four times | none | | T0L and T1L, low time, or the reset: 1133 ns, limit 1000 | 20: `jmp !y, zero               side 1 [2]` |
