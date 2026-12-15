<!---
This file generates the Tiny Tapeout datasheet page. Images must be under 512 kB each, 1 MB in total.
-->

## How it works

Chameleon is a protocol emulator: a chip that is reprogrammed after fabrication to speak digital protocols such as UART, SPI, I2C and low-speed USB. Four cycle-exact protocol engines share two bit-level lanes (CRC, bit stuffing, line coding, clock recovery) and a pin crossbar. A host microcontroller loads programs and data over SPI.

The design is written in Hardcaml. Architecture: `docs/architecture.md`. Instruction set: `docs/isa.md`.

This revision is the gate G1 build: a UART transmitter that proves the Hardcaml to GDS flow. A rising edge on `ui_in[0]` sends the byte on `uio_in[7:0]` on `uo_out[4]` at 115200 baud, 8N1. `uo_out[0]` is high while sending.

## How to test

Set the project clock to 60 MHz and reset. Put a byte on `uio_in`, raise `ui_in[0]`, and read the byte on the demo board's RP2350 UART RX (connected to `uo_out[4]`) at 115200 baud.

## External hardware

None. The demo board's RP2350 acts as the host and as the UART receiver.
