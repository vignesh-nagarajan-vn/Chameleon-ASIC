# Protocols

What runs on Chameleon, in detail. The short version is in the [write-up](writeup.md). The 37 protocols of the sealed list have their own table in [prereg.md](prereg.md), section 6, and the 75 of the public draw theirs in [draw/README.md](draw/README.md). Each folder in [programs/](../programs/) has a README with the setup, the limits and the test.

The tests on this page are simulation. The chip tests of all sealed and drawn protocols were also replayed on [FPGA boards](../fpga/acorn/README.md), with the same pins on every clock. A chip test runs the generated Verilog with the SRAM model, and a Python host that drives only the Tiny Tapeout pins, as the demo board will.

## Programs Outside the Sealed List

| Protocol | Roles | Programs (words) | Outside judge | Added |
|---|---|---|---|---|
| UART | TX; RX with framing errors and breaks | `uart_tx` (6), `uart_rx` (11) | sigrok `uart`, including frames it marks invalid | Design |
| UART through a lane | TX, RX | `lane_uart_tx` (4), `lane_uart_rx` (4) | sigrok `uart` | Design |
| SPI | Controller with streaming; target of any length | `spi_controller` (9), `spi_stream` (12), `spi_target` (22) | sigrok `spi` | Design |
| I2C | Controller: any transfer, repeated START. Target: reads, writes, clock stretching | `i2c_transfer` (28), `i2c_target` (93) | sigrok `i2c`, against bus models written from the I2C specification | Design, extended Dec 21 |
| USB low speed | TX; RX; tokens with CRC5 beside data with CRC16; a full HID device | `usb_ls_tx` (18), `usb_ls_rx` (24), `usb_ls_packets` (25), `usb_dev` (397) | sigrok `usb_signalling` and `usb_packet`; the Linux USB stack | TX at design; RX after the freeze |
| CAN 2.0B | Full node at up to 1 Mbit/s: transmit, receive, ACK, arbitration, retry | `can_tx` (13), `can_rx` (88), `can_node_tx` (71) | sigrok `can`, plus a bus with other nodes: a CAN controller model written from ISO 11898-1 that arbitrates and acknowledges | After the freeze |
| WS2812 | TX, also from a frame buffer read with `LD` | `ws2812` (5), `ws2812_framebuffer` (18) | Pulse widths against the datasheet; sigrok has no Python output for it | After the freeze |
| JTAG | Controller | `jtag` (3) | sigrok `jtag` against a TAP model; OpenOCD, GDB and a RISC-V core | After the freeze |
| SWD | Controller | `swd` (92) | sigrok `swd`, against a target model that injects WAIT and a parity error | After the freeze |
| PS/2 | Device (keyboard) | `ps2_device` (37) | sigrok `ps2`, plus clock timing and host inhibit | After the freeze |
| 10BASE-T Ethernet | TX and RX at 10 Mbit/s, both at once; link pulses sent and counted | `eth10_tx` (57, including the 17-word frame), `eth10_rx` (69) | zlib's CRC-32 on the FCS and scapy on the frame, decoded from the pins by a Manchester decoder written from IEEE 802.3; 802.3 pulse timing. Receive: a sender model with its own clock and edge jitter | After the freeze |
| ARP and ping over 10BASE-T | Answers requests on its own, up to 1,500-byte packets | `ping_answer` (165), `ping_send` (52) | The Linux network stack and `ping`; scapy recomputes each checksum | After the second freeze |
| Capture and replay | 8 pins in, 8 pins out | `capture` (12), `replay` (14) | sigrok `uart` reads the original line, the stored samples and the replay identically | v1.4 |
| I2C breakpoints | Sits between a controller and its devices; stops on a byte, shows it, changes it | `i2c_break` (230) | sigrok `i2c` on both sides of the chip; the Linux `lm75` and `at24` drivers and GDB | After the second freeze |
| Serial breakpoints | Sits in a serial line with flow control; stops before a byte, shows the bytes queued behind it, changes them | `uart_break` (98, plus a ring of 64) | sigrok `uart` on both sides of the chip; two Linux machines and GDB | After the second freeze |
| USB breakpoints | Sits in a low-speed cable, as a device to the computer and a host to the device; holds a report, shows it, changes it | `usb_break` (561 in three programs) | sigrok `usb_packet` on both cables; Linux's USB and HID drivers and GDB | After the second freeze |
| POCSAG pager | TX at 1200 and 2400 bit/s, through a lane | `pocsag_tx` (83) | multimon-ng | After the second freeze |
| AX.25 packet radio | TX at 1200 bit/s: HDLC frame through a lane, tones as a synthesized sine | `ax25_tx` (31), `afsk_tone` (49) | multimon-ng | After the second freeze |
| Weather sensors | TX of any on-off keyed frame from a table; tables for an AcuRite 609TXC and a Fine Offset WH2 | `ook_sensor` (66) | rtl_433 | After the second freeze |

The programs are short because the lanes and the ALU do most of the work.

![Program size per protocol, in words, as assembled from the committed programs, with the breakpoint programs at the top. The USB HID keyboard used by the Linux demo includes its descriptor tables.](images/programs.svg)

**Several at once.** One chip test runs four protocols on four engines and both lanes at the same time: USB transmit on lane 0, UART transmit from an engine, UART receive on lane 1, and WS2812 on a fourth pin ([test_concurrent_chip.py](../test/test_concurrent_chip.py)). Each line is decoded separately.

**How fast.** A sweep reran the chip tests at faster and faster settings until the outside check failed, once on the bare RTL and once with 10 ns of assumed pad delay each way ([rates.md](rates.md)). The SPI controller reaches 5 Mbit/s, CAN transmit 3.16 Mbit/s, a full CAN node 1 Mbit/s, JTAG and SWD 3.75 MHz, and a UART through a lane 30 Mbit/s between two lanes on one clock. The I2C target is the slowest at 833 kHz, or 779 kHz with the pad delay. These are simulations, not silicon.

**In the middle of a link.** The crossbar can forward one device's line to another while an engine listens. In [test_sniff_chip.py](../test/test_sniff_chip.py) the host reads `temp=21` from a UART link in passing. It then changes one crossbar register, and from then on the chip rewrites the field in transit: sigrok reads `temp=91` at the far end. With `ST`, a 12-word program records 8 pins into memory, and a 14-word program plays them back.

![Capture and replay: a UART line recorded from a device at one pin and played back at another 767 µs later; sigrok reads the same bytes from both lines](images/trace-replay.svg)

*Capture and replay. Edges move by up to one sample period, 0.27 µs here, which UART tolerates.*

## Added After the First Freeze

On 2026-12-20 I froze the RTL with the tag `rtl-freeze`. In the hours that followed, five new protocols and USB receive arrived as firmware, each with a program, a README and a chip test.

![Timeline from git: the programs written after the first hardware freeze with the commit that added each, the second freeze, and the opening of the sealed list. The programs of the sealed list and of the public draw have one row each](images/timeline.svg)

| Protocol | What the chip had to offer |
|---|---|
| USB low-speed receive | Lane: DPLL, NRZI decode, destuffing, sync match, CRC16 residue check |
| CAN 2.0A transmit | Lane: CRC15 by register, stuffing after 5 identical bits; the engine turns stuffing off for the fixed-form tail |
| WS2812 LEDs | Engine: side-set and delays shape each 1.25 µs bit |
| JTAG controller | Engine: a two-instruction loop shifts host-built (TMS, TDI) pairs and returns TDO |
| SWD controller | Engine: turnaround cycles, a branch on the 3-bit ACK, parity computed and checked with the ALU |
| PS/2 device | Engine: open drain through output enables, odd parity, waits out a host inhibit |

CAN went further on 2026-12-22, after the second freeze: a receiver that acknowledges and a transmitter that arbitrates make a full node, on two engines and both lanes. In the test it starts in the same bit as another node nine times, and the lower identifier always goes through undamaged, down to a difference in the last of 29 bits.

None of them needed a register, opcode or mode named after it. To be fair: CAN and USB appear in the lane's design matrix ([below](#lane-settings-per-protocol)), so the lanes were built with them in mind, though with no CAN or USB logic. No hardware was added for WS2812, JTAG, SWD or PS/2.

The RTL was then reopened once, for ISA v1.4: loads and stores into the program memory, and a second CRC preset per lane (D-28). 10BASE-T Ethernet and capture and replay use them.

## One Protocol, Two Ways

The instruction set ([isa.md](isa.md)) has 32-bit instructions, PIO-style side-set and delay, `X` and `Y` registers with an ALU, `WAIT` with timeouts, event flags, `LD` and `ST`, and lane commands. UART transmit shows how work moves from an engine to a lane.

On an engine alone, from [programs/uart_tx](../programs/uart_tx/uart_tx.cham), the program times every bit itself:

```
.program uart_tx
.side_set 1
    set pindirs, 1, 1 side 1
.wrap_target
    pull block      side 1
    set x, 7        side 0 [1]
bitloop:
    out pins, 1
    jmp x--, bitloop
    nop             side 1
.wrap
```

Through a lane, from [programs/lane_uart](../programs/lane_uart/lane_uart_tx.cham), the engine hands over whole 10-bit frames and the lane times every bit. The engine's speed no longer limits the baud rate:

```
.program lane_uart_tx
    lane sel 0
    lane mode 1
.wrap_target
    pull block
    out lane, 10
.wrap
```

## Protocols That a Number Invented

A compiler in [tools/chameleon/protogen](../tools/chameleon/protogen/__init__.py) writes the sender and the receiver of a one-wire protocol from its data sheet. A public random number drew 1,000 such data sheets: 927 run on the RTL, 0 fail and 73 are refused as too fast ([random-protocols/README.md](random-protocols/README.md), [explainer](explainers/24-random-protocols.md)). They count nowhere else on this page.

To make a protocol of your own, change [example.json](random-protocols/example.json). The first command prints its two programs and needs only Python 3. The second sends and receives frames on the chip's RTL and needs Verilator:

```bash
cd tools
python3 -m chameleon.protogen.compiler ../docs/random-protocols/example.json
python3 -m chameleon.protogen.bench ../docs/random-protocols/example.json
```

## From One Protocol to Another

[translate.py](../tools/chameleon/protogen/translate.py) puts the receiver of one data sheet and the sender of another on the chip, with a third program that moves the bits between them. 471 of 500 random pairs work on the RTL, 0 fail and 29 are refused ([translator/README.md](translator/README.md)). So do ten pairs of protocols that exist, read by sigrok: NEC to DALI, SIRC to DMX512, RC-5 to DSI, DALI to SIRC, DSI to RC-5, LIN to DMX512, DMX512 to S.Bus, S.Bus to DMX512, HDMI CEC to DALI and Qi to DSI. For two data sheets of your own:

```bash
cd tools
python3 -m chameleon.protogen.translate a.json b.json
```

## Lane Settings per Protocol

Nothing in a lane names a protocol. Each column below is a register setting. The rows are the design matrix, not a list of what is built. For the programs that are built, a script reads the settings back from the assembled code and the test's register writes ([lane-matrix.md](lane-matrix.md)).

| Protocol | CRC | Stuffer | Codec | DPLL | Sync |
|---|---|---|---|---|---|
| USB low speed | CRC5, CRC16 | 6 ones | NRZI, differential | yes | `KJKJKJKK` |
| CAN | CRC15 | 5 identical | NRZ | yes (resync) | no |
| 10BASE-T | CRC32 | no | Manchester | yes | SFD |
| HDLC / SDLC | CRC16-CCITT | 5 ones | NRZ or NRZI | yes | flag `0x7E` |
| 1-Wire, SMBus PEC | CRC8 | no | NRZ | no | no |
| UART RX at high rates | no | no | NRZ | yes | start bit |
| IR, DALI, RF links | optional | no | Manchester | yes | preamble |

Source: [architecture.md](architecture.md) section 4.4. CAN shows the payoff: a CRC15 polynomial in a register, a stuff rule of five identical bits, and 13 words of program to transmit.

## Traces

The labels are sigrok's output, not added by hand.

![USB low speed from lane 0: SYNC, PID and payload, with NRZI and bit stuffing done by the lane, decoded by sigrok usb_signalling](images/trace-usb.svg)

![CAN 2.0A at 500 kbit/s: identifier, DLC and payload, decoded by sigrok can](images/trace-can.svg)

![I2C controller on an open-drain bus resolved against a target model: address, ACK, data and NACK, decoded by sigrok i2c](images/trace-i2c.svg)
