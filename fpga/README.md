# The chip on an FPGA board

**The frozen chip has run on real FPGA boards since 2026-12-28.** That is the build in [acorn/](acorn/README.md), for boards that fpgas.online lends over the internet, with all rules and results. [debugger/](debugger/README.md) puts a processor and models of its devices next to the chip, and [arty/](arty/README.md) connects it to a real Ethernet part.

This page is about an older build for another board. It has never run on one, because I do not own it. The file is built, its timing is computed and its netlist is tested in simulation. Nobody has loaded it yet.

It is made for a [ULX3S](https://github.com/emard/ulx3s) with a Lattice ECP5-85F, by Yosys and nextpnr. `src/chameleon.v` goes in as it is. Around it are a clock, a reset, the pads and a memory.

```sh
fpga/build.sh synth                 # map the design, about a minute
fpga/build.sh prove                 # the memory behaves like the SRAM macro of the chip
fpga/build.sh bit 1                 # place, route and write build/chameleon.bit
python3 fpga/test.py                # chip tests on the mapped netlist, about 20 minutes on 4 cores
```

The tools are in the [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build). The [workflow](../.github/workflows/fpga.yaml) does all of it and keeps the bitstream as the artifact `chameleon-ulx3s-85f`.

## Load it

```sh
openFPGALoader -b ulx3s fpga/build/chameleon.bit
```

This writes the FPGA's memory, not its flash. After a power cycle the board is as before.

| Pins | Board | Direction |
|---|---|---|
| `uio[0..7]` | `gp[0..7]` | both |
| `ui[0..7]` | `gn[0..7]` | in. The host's SPI port is `ui[5]` MOSI, `ui[6]` SCK, `ui[7]` CS_N |
| `uo[0..7]` | `gp[14..21]`, and the eight LEDs | out. `uo[7]` is MISO |
| reset | the PWR button | hold it to reset the chip |

All pins work at 3.3 V. The project clock is **30 MHz**, half of the chip's 60 MHz. A program that is made for 60 MHz needs its dividers halved, and its highest bit rate halves too.

## Speed

**42 MHz in the middle of ten placements, 39 to 44.** The chip's own 60 MHz is not reached, so the bitstream is built for 30 MHz. The design takes 13,841 of 83,640 lookup tables, 4,430 flip-flops and 2 of the 208 block RAMs. nextpnr was asked for 60 MHz each time:

| Seed | MHz | Lookup tables in the slowest path | Of its ns, in wires |
|---|---|---|---|
| 1 | 42.0 | 17 | 19.3 of 23.8 |
| 2 | 39.2 | 18 | 20.7 of 25.5 |
| 3 | 41.9 | 19 | 18.9 of 23.9 |
| 4 | 42.5 | 17 | 19.0 of 23.5 |
| 5 | 42.1 | 18 | 19.0 of 23.8 |
| 6 | 42.3 | 18 | 18.9 of 23.7 |
| 7 | 40.9 | 18 | 19.6 of 24.4 |
| 8 | 38.8 | 18 | 21.0 of 25.8 |
| 9 | 41.8 | 18 | 19.2 of 23.9 |
| 10 | 44.0 | 17 | 18.2 of 22.7 |

These are the numbers of the [workflow's](../.github/workflows/fpga.yaml) first complete run.

The slowest path starts at the counter that says whose turn it is, goes through the execute stage of the engines and an instruction for a lane, and ends in the lane's queue of bits. It is the chip's own long path. In the 130 nm layout it is fast enough for 60 MHz, with the margin that the [timing report](../docs/evidence.md) shows. Four fifths of the time here is in the wires between the lookup tables.

`-nowidelut` keeps Yosys from using the wide multiplexers of the ECP5. That saves a fifth of the lookup tables at the same speed: 13,699 instead of 16,807, and 41.7 MHz instead of 40.9 for the first seed. Those four numbers come from my own computer, whose Yosys is a little older than the one in the workflow.

## What was checked

| Check | How | Can it fail? |
|---|---|---|
| The memory | Yosys proves that the block RAM description and the foundry's model of the SRAM macro stay equal, bit by bit, whatever the ports do ([sram.ys](sram.ys)) | A description that returns the old word on a write has to break the proof |
| The mapped design | 24 chip tests from `test/`, unchanged, on the netlist of lookup tables, flip-flops and block RAM ([test.py](test.py)) | A netlist with one inverted lookup table, and one with a memory address pin tied off, have to fail |
| Speed | Ten placements, nextpnr's timing analysis | The build of the bitstream stops if 30 MHz is not met |

The tests are UART, SPI and I2C in both roles, CAN and USB with a lane, a loop between two engines over a lane, programs that use the memory, a breakpoint on an I2C bus, and the power-up script of `bringup/`.

## What it does not show

- Nothing about a real board: supply, pads, cables, or whether the pin file has a typing error. The sites come from the board's own [constraint file](https://github.com/emard/ulx3s/blob/master/doc/constraints/ulx3s_v20.lpf).
- The simulated netlist is the one before placement, without delays. Timing is the analysis of nextpnr alone.
- Yosys has no behaviour for two cells: the PLL and the block RAM. [sim/cells.v](sim/cells.v) has mine, from Lattice's guides. The proof above is about the description that Yosys maps, not about the mapped cell.
- The host's SPI port and all protocol rates are tested at the chip's own timing in clocks. At 30 MHz every one of them takes twice as long.
