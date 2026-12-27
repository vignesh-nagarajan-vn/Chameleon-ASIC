# The board with a chip made of gates

[board/](../README.md) runs the first day with the chip from its Hardcaml source. Here a netlist takes the chip's place: the design as mapped to an FPGA, or the routed gates of the frozen chip. The real MicroPython still types on the other side. All of it is simulation.

```sh
board/gates/build.sh
python3 board/gates/compile.py fpga/build/netlist.v board/build/fpga.gates    # after fpga/build.sh synth
python3 board/check.py --quick --gates board/build/fpga.gates
```

## Result

| The chip as | Cells | The self-test in MicroPython | One run takes |
|---|---|---|---|
| The design mapped to an ECP5-85F ([fpga/](../../fpga/README.md)) | 16,022 gates, 4,430 flip-flops, 2 block RAMs | 38 of 38 rows PASS | 70 s |
| The routed gates of the frozen chip | 34,918 gates, 4,414 flip-flops, the SRAM macro | 38 of 38 rows PASS | 105 s |

The second row is from [run 52066398151](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52066398151). The file is the netlist of the harden that the project submits, from its own CI run.

The thermometer of [board/examples/](../examples/) works with both: the chip reads -7.25 degrees over I2C. So does [the breakpoint at the Python prompt](../README.md#a-breakpoint-on-an-i2c-bus-at-the-python-prompt) with the routed gates: the thermometer sends 21, and MicroPython reads 91 ([run 52105412809](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52105412809)).

## How many broken gates does the self-test notice?

One gate of the routed chip was held at 0 or at 1, and the board ran the whole self-test. 1,000 times, with random gates out of 78,664 possible faults. **The self-test noticed 211 of 1,000**, 21 % (19 to 24 % for all of them, at 95 % confidence).

| What the self-test said first | Of the 211 |
|---|---|
| An engine and its interrupt | 73 |
| A lane sends to itself | 83 |
| The memory gives back another word | 13 |
| The chip does not answer with its number | 13 |
| A pin | 29 |

That is no surprise. The self-test asks whether every pin and every block is alive, and it tries each block with one byte. But "38 of 38 PASS" alone would not say that a chip is good.

## A longer first-day test

A self-test with 38 rows cannot look at 35,000 gates. [deeptest.py](../examples/deeptest.py) tries. It needs the same board and no more wires:

- A block is made from a number: four random programs of 16 words, random data, and a random setting for every register of the engines, the lanes and the crossbar. The script stores only the number and a checksum of the right answers.
- In seven of eight blocks two engines each drive a lane instead: random bits go out through a random CRC, stuffing rule and line code, and the lane's own receiver takes them back in. The other two engines pass words from the host back to the host, call a routine from a routine, or store a register after every instruction.
- All four engines run at once. The script moves the inputs, reads the pins, and reads everything back that the host can read. Then it starts the same programs again on what they left behind. At the end it connects the output pins to other sources, six times.
- A pad that the chip does not drive shows as well: the script turns on the microcontroller's pull-ups, then its pull-downs.
- Random programs often depend on when the host does something. [choose.py](choose.py) plays each block 64 times on the Verilog, with random registers at power-up and hosts of different speed: 4 to 750 clocks between two edges, and pauses. It keeps the blocks that always answer the same: 60 of the first 462 numbers.
- [cover.cpp](cover.cpp) then breaks 511 gates at a time, one in each copy of the chip, and says which block sees which. Blocks that see nothing new are left out.

**The 54 blocks notice 66,089 of all 78,664 faults, 84 %** ([run 52105412809](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52105412809)). No sample this time: every output of every gate, stuck at 0 and stuck at 1. The self-test noticed 21 % of a random sample. The first block alone notices 32 %. For this count [cover.cpp](cover.cpp) drives the pins as the script does, without the microcontroller. MicroPython ran all 54 blocks on a good chip, and one of them on the routed gates.

![Which broken gates does a first-day test notice?](coverage.svg)

The script takes 52 seconds of the board's own time. The blocks were chosen with 2,044 random faults of another netlist, one that Yosys made before any layout. There they noticed 84 %, and 83 % of 2,044 others.

## How it works

| File | What it does |
|---|---|
| [compile.py](compile.py) | Turns a netlist into a list of truth tables, flip-flops and memories. Yosys only reads the Verilog. The tables of the foundry's cells come from its liberty file, those of the FPGA's cells from the parameters in the netlist |
| [sim.cpp](sim.cpp) | After a clock it computes only the gates whose inputs changed. When the whole chip goes around in a loop, it proves with unknown values that the loop goes on, and leaves the rest out |
| [gates.mjs](gates.mjs) | Lets the board talk to it as to the other chip |
| [test.mjs](test.mjs) | Compares every output with the RTL after every clock |
| [faults.py](faults.py) | Breaks one random gate at a time, and asks the self-test |
| [cover.cpp](cover.cpp) | 511 broken chips and a good one side by side, one bit of a machine word for each. Only the pins count |
| [choose.py](choose.py), [rtl.cpp](rtl.cpp) | Pick the blocks of the longer test, and check them again on the Verilog |
| [coverage.py](coverage.py) | Every fault against all blocks |
| [picture.py](picture.py) | Draws [results.json](results.json) |

The board needs 400 million clocks of the chip for one self-test. Verilator runs a netlist like this at fewer than 10,000 clocks a second, which would take half a day. The chip waits most of that time, so this takes about a minute.

## How it can fail

- `test.mjs` compares the gates with the RTL, clock by clock: random words in the program memory, random frames to random registers, pins that move and pins that rest. A stuck net has to be found, and so does a clock counter that is wrong after the shortcut.
- This test found one fault of ours. The JavaScript chip of [to_js.ml](../to_js.ml) let the registers go one clock before a flip-flop does when the reset ends. Nothing on the board could see that, but its clock counter was ahead by one.
- `check.py --quick` breaks a pad as well. Its three rows have to fail, and no other. This found a fault of this folder: a pad of the FPGA read what the design drove, not what was on the broken wire.
- [check_cover.py](check_cover.py) breaks random gates one at a time in `sim.cpp` and compares with what `cover.cpp` said. Every one has to agree, and so do all answers of the good chip.
- `deeptest.py` with one wrong checksum has to report that block and no other. With one bit of a program changed, every block has to give another checksum.
- The board itself found faults in how the blocks were chosen. The first blocks passed a few trials on the Verilog, and then five of 21 failed in MicroPython. In some, a pin of `uio` was connected to itself and remembered its past. In others a register depended on how long Python takes between two starts, or on one pause in the wrong place. No pin feeds itself now, and there are 64 trials.
- `faults.py` runs the board without a fault first. If the self-test fails there, the count is worth nothing and the run stops.

## What it does not show

- **No timing.** A gate answers at once. Whether the chip is fast enough is a question for [timing analysis](../../docs/layout-margin.md).
- **A stuck net is a simple picture of a broken chip.** Real faults can also be slow gates, shorts between wires, or bad cells of the memory. The count says how much of the chip the self-test looks at, not how many chips come back broken.
- `uart_loop` and the light strip are left out: a lane or an engine is busy all the time there, and that would take hours.
- The clock tree is part of the count of faults, but not of the comparison with the RTL: every flip-flop sees the same edge.
