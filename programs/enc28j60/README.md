# Microchip ENC28J60 Ethernet controller

Public draw #14, group (b): SPI commands. No new program words, the controller is
`programs/spi_controller/spi_stream.cham`.

The host words are the seven commands of the data sheet: read and write control
register, read and write buffer memory, bit field set and clear, system reset. A read
of a MAC register has one dummy byte more. The test runs them at 1.5 MHz against a
model with banks and a buffer memory.

Source: [Microchip
DS39662E](https://ww1.microchip.com/downloads/en/DeviceDoc/39662e.pdf), section 4 and
the SPI timing table. Opened and compared on 2026-12-25. The program and the test agree
with it.

Limits: host role only. No Ethernet frame leaves the model.
