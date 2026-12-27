# The board with a chip made of gates

[board/](../README.md) runs the first day with the chip from its Hardcaml source. Here a netlist takes the chip's place: the design as mapped to an FPGA, or the routed gates of the frozen chip. The real MicroPython still types on the other side. All of it is simulation.

```sh
g++ -O3 -o board/build/gates board/gates/sim.cpp
python3 board/gates/compile.py fpga/build/netlist.v board/build/fpga.gates    # after fpga/build.sh synth
python3 board/check.py --quick --gates board/build/fpga.gates
```

## Result

| The chip as | Cells | The self-test in MicroPython | One run takes |
|---|---|---|---|
| The routed netlist of the frozen chip ([run 52066398151](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52066398151)) | 34,918 gates, 4,414 flip-flops, the SRAM | 38 of 38 rows PASS | 105 s |
| The design mapped to an ECP5-85F ([fpga/](../../fpga/README.md)) | 16,022 gates, 4,430 flip-flops, 2 block RAMs | 38 of 38 rows PASS | 70 s |

The thermometer of [board/examples/](../examples/) works with these gates too: the chip reads -7.25 degrees over I2C.

## How it works

| File | What it does |
|---|---|
| [compile.py](compile.py) | Turns a netlist into a list of truth tables, flip-flops and memories. Yosys only reads the Verilog. The tables of the foundry's cells come from its liberty file, those of the FPGA's cells from the parameters in the netlist |
| [sim.cpp](sim.cpp) | After a clock it computes only the gates whose inputs changed. When the whole chip goes around in a loop, it proves with unknown values that the loop goes on, and leaves the rest out |
| [gates.mjs](gates.mjs) | Lets the board talk to it as to the other chip |
| [test.mjs](test.mjs) | Compares every output with the RTL after every clock |
| [faults.py](faults.py) | Breaks one random gate at a time, and asks the self-test |

The board needs 400 million clocks of the chip for one self-test. Verilator runs a netlist like this at fewer than 10,000 clocks a second, which would take half a day. The chip waits most of that time, so this takes about a minute.

## How it can fail

- `test.mjs` compares the gates with the RTL, clock by clock: random words in the program memory, random frames to random registers, pins that move and pins that rest. A stuck net has to be found, and so does a clock counter that is wrong after the shortcut.
- This test found one fault of ours. The JavaScript chip of [to_js.ml](../to_js.ml) let the registers go one clock before a flip-flop does when the reset ends. Nothing on the board could see that, but its clock counter was ahead by one.
- `check.py --quick` breaks a pad as well. Its three rows have to fail, and no other. This found a fault of this folder: a pad of the FPGA read what the design drove, not what was on the broken wire.
- `faults.py` runs the board without a fault first. If the self-test fails there, the count is worth nothing and the run stops.

## What it does not show

- **No timing.** A gate answers at once. Whether the chip is fast enough is a question for [timing analysis](../../docs/layout-margin.md).
- **A stuck net is a simple picture of a broken chip.** Real faults can also be slow gates, shorts between wires, or bad cells of the memory. The count says how much of the chip the self-test looks at, not how many chips come back broken.
- `uart_loop` and the light strip are left out: a lane or an engine is busy all the time there, and that would take hours.
- The clock tree is part of the count of faults, but not of the comparison with the RTL: every flip-flop sees the same edge.
