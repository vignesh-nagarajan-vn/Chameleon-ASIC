# ST ST25R39xx NFC reader (SPI)

Public draw #31, group (b): registers, FIFO and direct commands on SPI.

| Role | Program | New words |
| --- | --- | --- |
| Controller, SPI mode 1 | `spi_stream_mode1.cham` | the bit loop; the host words are those of `spi_stream` |

The library's `spi_stream` is mode 0. This part takes MOSI at the falling edge, so the
clock moves by half a bit. The host words read and write registers of space A and B, load
and read the FIFO, and send direct commands.

Source: [ST DS12484, revision
8](https://www.st.com/resource/en/datasheet/st25r3916.pdf), section 4.3, tables 11 and
117. Opened and compared on 2026-12-25. The program and the test agree with it.

Limits: controller role only, no RF. The part takes 10 Mbit/s; the test runs at 1.5
Mbit/s. Test registers are not used.
