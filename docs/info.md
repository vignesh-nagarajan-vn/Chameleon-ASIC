<!---
This file generates the Tiny Tapeout datasheet page. Images must be under 512 kB each, 1 MB in total.
-->

## How it works

Chameleon is a protocol emulator: a chip that is reprogrammed after fabrication to speak digital protocols. The repository has tested programs for UART, SPI and I2C in both roles, low-speed USB transmit and receive, CAN, JTAG, SWD, PS/2, WS2812 LEDs and 10BASE-T, in `programs/`. 37 more were drawn by a rule from the sigrok decoder list and added after the hardware was frozen. Three programs put breakpoints on a live bus: the chip sits in an I2C bus, a serial line or a low-speed USB cable, stops it at a chosen byte, and lets the host change that byte. Four cycle-exact protocol engines run programs from a shared 1024 x 32 program memory (an IHP SRAM macro), time-sliced on one pipeline. A host microcontroller loads the programs, configures and starts the engines, and moves data through each engine's FIFOs over SPI.

The design is written in Hardcaml. Architecture: `docs/architecture.md`. Instruction set: `docs/isa.md`. Host protocol and register map: `docs/host-interface.md`.

Two lanes do the work on every bit that would take an engine too long: CRC, bit stuffing, line coding, clock recovery and sync. A pin crossbar routes any pin of an engine or a lane to any protocol pin, with inversion, open drain and input glitch filters. After reset it uses this map:

| Pins | Use |
|---|---|
| `ui_in[4:0]`, `uio_in[2:0]` | Inputs of every engine (pins 0 to 7) |
| `uo_out[5:0]` | Engine 0 pins 0 to 5 |
| `uio[7:0]` | Engine 1 pins 0 to 7, with their output enables |

## How to test

Set the project clock to 60 MHz and reset. The host interface is SPI mode 0, at most 5 MHz:

| Pin | Signal |
|---|---|
| `ui_in[7]` | `HOST_CS_N` |
| `ui_in[6]` | `HOST_SCK` |
| `ui_in[5]` | `HOST_MOSI` |
| `uo_out[7]` | `HOST_MISO` |
| `uo_out[6]` | `HOST_IRQ` |

Frames are `0x01, ADDR[15:8], ADDR[7:0], words...` to write and `0x02, ADDR[15:8], ADDR[7:0], 0x00, words...` to read, with 32-bit words MSB first.

1. Read word address `0x1400`. It returns `0x43480002`.
2. Write the `uart_tx` program (`programs/uart_tx`) to address 0, and engine 0's configuration to `0x1000-0x1003` (`tools/chameleon/host.py` computes the words). Use a divider of `60e6 / (8 x baud)` in 16.8 fixed point, and pin base 4 so TX lands on `uo_out[4]`.
3. Write 1 to `0x1008` to start engine 0.
4. Write bytes, one per word, to `0x1020` (engine 0's TX FIFO). Read `0x1022` first: bits 1:0 are the number of words waiting, at most 2.
5. The demo board's RP2350 UART RX, on `uo_out[4]`, receives the bytes.

`bringup/` has a self-test for the demo board that does these steps and more. So far there is no chip: everything has run in simulation, and the design also on FPGA boards ([fpga/acorn](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/main/fpga/acorn/README.md)).

## External hardware

None for the first test. The demo board's RP2350 acts as the SPI host and as the UART receiver. An open-drain bus such as I2C needs pull-up resistors, and USB and Ethernet need their own electrical interface.
