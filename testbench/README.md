# SystemVerilog Testbench

One chip speaks UART, SPI and I2C at the same time, with random traffic at random speeds. The testbench is plain SystemVerilog, and it needs nothing but a recent Verilator. The one of the [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) works. Version 5.020, as in Ubuntu 24.04, is too old:

```bash
bash testbench/run.sh
```

It was written from the [host interface](../docs/host-interface.md), the READMEs of the four programs and the I2C specification, by a session that had not opened the RTL.

## What Is Connected

| Engine | Program | At the other end |
|---|---|---|
| 0 | [uart_tx](../programs/uart_tx) | A UART receiver |
| 1 | [uart_rx](../programs/uart_rx) | A UART transmitter with a clock up to 1 % off |
| 2 | [spi_stream](../programs/spi_controller) | An SPI target that answers with random bytes |
| 3 | [i2c_transfer](../programs/i2c_controller) | A 256-byte I2C memory that stretches the clock |

A host loads the programs over the chip's SPI, reads them back and starts the engines. Then it keeps all four busy, as a microcontroller would. Every round starts from reset with other speeds: 57,600 to 1,000,000 baud, SPI up to 5 MHz, I2C up to 375 kHz.

![UART, SPI and I2C at the same time: 100 microseconds of eight wires, with the bytes that each carries](../docs/images/buses.svg)

## What Is Checked

- **Every byte in both directions**, and the contents of the I2C memory at the end of each round.
- **The rules of each bus on every clock**, as assertions in [i2c_rules.sv](i2c_rules.sv), [spi_rules.sv](spi_rules.sv) and [uart_rules.sv](uart_rules.sv). The I2C times are those of the specification, UM10204.
- **The rules themselves.** The testbench breaks one thing at a time, and the rule for it has to notice. A rule that can never fire would look like a pass.

| Planted fault | Noticed by |
|---|---|
| A line driven high instead of let go | `open_drain` |
| SDA moves in the middle of a byte | `sda_stable` |
| The clock is low, or high, for too short a time | `clock_low`, `clock_high` |
| Data changes just before the clock rises | `data_setup` |
| START too early, or too short | `start_setup`, `start_hold` |
| STOP too early, or START right behind it | `stop_setup`, `bus_free` |
| MOSI moves while the target samples | `mosi_stable` |
| The clock is high when a transfer opens | `clock_rests_low` |
| Clocks without a chip select, or too few of them | `no_clock_unselected`, `whole_bytes` |
| A spike on the clock | `no_runt_clock` |
| A spike on the UART line, or a rate 3 % off | `edge_in_place` |
| A stop bit that is low | `stop_bit` |
| One wrong bit in one instruction | the comparison of the bytes |

## Results

| [Run in CI](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52032013547), 2026-12-27 | |
|---|---|
| Random rounds, each from reset | 2,000 |
| Bytes and words compared | 229,310, none wrong. 113,310 are traffic, the rest is the chip's ID and the program read back |
| Assertions broken | 0 |
| Clocks with all four engines in a transfer | 7,065,142 |
| Planted faults | 18 of 18 noticed, each by the rule named above |

The workflow [SystemVerilog testbench](../.github/workflows/testbench.yaml) repeats this on every change of the chip, of these programs or of the testbench. While it was written it found faults only in itself, none in the chip.

## What This Does Not Show

- The models of the other ends are ours. In most other chip tests sigrok reads the wires, and in the [demos](../docs/bench.md) Linux and GDB do.
- It is the RTL, without delays, and only the four programs above.
- `uart_rx` holds two bytes, and the sender waits for the host. A sender that does not wait can lose bytes.
