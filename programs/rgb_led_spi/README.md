# RGB LED string with clock and data (WS2801)

Public draw #12, group (b).

| Role | Program | New words |
| --- | --- | --- |
| Controller | `programs/spi_controller/spi_stream.cham`, CS_N not connected | none |
| LED driver in the string | `rgb_led.cham` | all, one engine |

Three bytes per LED, red first, highest bit first, data valid at the rising clock edge.
A driver keeps the first three bytes and passes the rest on. A pause of 500 us shows
the colors and starts the next frame.

Source: [Worldsemi WS2801 data
sheet](https://cdn-shop.adafruit.com/datasheets/WS2801.pdf), gray scale data word format
and timing, figure 10. Opened and compared on 2026-12-25. The program and the test agree
with it.

Limits: the LED role follows clocks up to about 1 MHz. It gives the color to the host.
PWM of the LED pins is not part of it.
