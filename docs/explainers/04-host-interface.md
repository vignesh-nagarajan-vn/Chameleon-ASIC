# The host interface: how a computer talks to the chip

## What it is

The chip has no processor and no program of its own when it powers up. Something outside it, the host, has to load the engine programs, set them up, start them, and feed them data. On the Tiny Tapeout demo board the host is the RP2040 microcontroller. In tests it is a Python model of an SPI controller.

The host talks over SPI, using three input pins (chip select, clock, data in) and one output pin (data out). A fifth pin, `HOST_IRQ`, lets the chip ask for attention. The full protocol is in [host-interface.md](../host-interface.md).

## Everything is an address

The interface has only two commands: write words and read words. Everything the host can touch has an address:

- program memory, 1024 words;
- each engine's configuration, control, debug and FIFO registers;
- global registers: the chip ID, the event flags, interrupt mask and status, the cycle counter.

Starting an engine is a write of 1 to its `CONTROL` register. Sending a byte to a UART engine is a write to its `TX_FIFO` address. Loading a program is a burst write to program memory, where the address increments after each word. The FIFO addresses do not increment, so a burst of words streams into one FIFO.

Two commands, instead of the separate register, memory, FIFO, status and debug commands in PLAN section 5.5, keep the hardware small and make the host driver almost trivial. The measured cost of the whole interface (SPI target, address decode, and the pin registers) is about 365 cells, against an estimate of 2,000.

## The three pieces

1. **`host_spi.ml`** turns SPI bits into word reads and writes. The SPI pins are sampled by the 60 MHz chip clock, so the host's clock must be slow enough to be seen: at most 5 MHz (decision D-23, provisional).
2. **`host_regs.ml`** decodes the address and drives the engine block: config writes, start and stop pulses, FIFO pushes and pops, flag writes, debug reads.
3. **`chip.ml`** wires these to the engine block, the SRAM macro and the pins.

## Why reads are tricky

A read has a one-byte gap (the turnaround byte) between the address and the data. The chip uses it to fetch the first word. The next word is fetched during the last byte of the current one. Program memory is the slow case: the memory has one port, and running engines use it to fetch instructions. A host access waits for a clock where the engine due next is not running. If all four engines run, the access gives up after 4 clocks, a write sets the `PM_BUSY` bit, and a read returns 0. The fix is simple: stop one engine before loading code.

## How it is tested

- Hardcaml expect tests drive each piece alone: SPI frames against a fake register bus, and register reads and writes against the real engine block.
- `test/chip` runs the whole chip core in Icarus Verilog with the IHP SRAM macro's own simulation model from the PDK. A Python SPI host loads the `uart_tx` program, configures and starts engine 0, and pushes bytes into its FIFO. The upstream sigrok UART decoder then reads the TX pin and must find exactly those bytes, at 1 Mbaud and at 115200 baud.

## What is not done yet

- The protocol pins go through a temporary fixed map (`chip.ml`) until the crossbar exists.
- The chip core is not yet the Tiny Tapeout top module. It becomes the top once it hardens with the SRAM macro.
- Single-step and breakpoints are not built.
