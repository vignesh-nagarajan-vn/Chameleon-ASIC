# Write-up figures

From the repository root in the [WSL environment](../PLAN.md#10-environment-setup), install the WaveDrom renderer once and run the build.

```sh
python -m pip install --target ~/.cache/cham-figures wavedrom==2.0.3.post3
scripts/figures/build.sh
```

The [build](../../scripts/figures/build.sh) uses the existing Icarus, cocotb, sigrok, GTKWave `fst2vcd`, KLayout and PDK installations. It needs Git history with the `rtl-freeze` tag and a completed local harden. It does not run LibreLane. It reads `~/build/chameleon/runs/wokwi/final/`. Set `FIGURES_FINAL` for another final directory, `FIGURES_LYP` for the layer properties and `FIGURES_KLAYOUT` for a Python interpreter with KLayout.

## Architecture and layout

| Figure | Builder or source in [scripts/figures](../../scripts/figures/) | Evidence |
| --- | --- | --- |
| F2 [Engine slots](engine-pipeline.svg) | `diagrams.py`, `engine-pipeline.json` | [Architecture §2](../architecture.md), [ISA §4.7](../isa.md). Full-rate example with E0 performing a load or store. |
| F3 [Engine datapath](engine.svg) | Hand-drawn `engine.svg` | [Architecture §§2–3](../architecture.md) |
| F4 [Lane](lane.svg) | Hand-drawn `lane.svg` | [Architecture §4.1](../architecture.md), [ISA §4.5](../isa.md) |
| F5 [Pin](pin.svg) | Hand-drawn `pin.svg` | [Architecture §§5 and 5.1](../architecture.md) |
| F6 [SPI frames](host-spi.svg) | `diagrams.py`, `host-spi.json` | [Host interface §2](../host-interface.md). Hatched fields are ignored. |
| F7 [Layout](floorplan.svg) | `diagrams.py` embeds the PNG from [render_gds.py](../../scripts/render_gds.py) | `final/gds/*.gds`, SG13CMOS5L layer properties. Callouts assume the current lower-left SRAM placement. Check them if the floorplan changes. |

F2 and F4 illustrate the accepted ISA v1.4 specification. The layout and traces reflect the harden and simulation inputs available at build time. The existing block drawing and unannotated PNG are separate assets.

## F8 · protocol traces

[Capture](../../scripts/figures/capture.sh) runs each test separately in a temporary bench and converts its FST dump to VCD. [The renderer](../../scripts/figures/wave.py) samples top-level pins on falling clock edges and feeds them to [the sigrok oracle](../../tools/chameleon/oracle.py). Time starts at the left edge of each excerpt. The clock period and decoder rates come from the tests.

| Trace | Test | Decoder and scope |
| --- | --- | --- |
| [UART](trace-uart.svg) | [chip_uart_tx_sigrok](../../test/test.py) | `uart`, first baud rate |
| [SPI](trace-spi.svg) | [chip_spi_controller](../../test/test_spi_controller_chip.py) | `spi`, both controller transfers |
| [I²C](trace-i2c.svg) | [chip_i2c_controller](../../test/test_i2c_controller_chip.py) | `i2c`, resolved SCL and SDA including the target response |
| [USB low speed](trace-usb.svg) | [chip_usb_ls_data0](../../test/test_usb_chip.py) | `usb_signalling`, initial bytes assembled LSB first from decoded bits |
| [CAN](trace-can.svg) | [chip_can_tx](../../test/test_can_chip.py) | `can`, transmit header and payload. There is no receiver to acknowledge this frame. |

## F13 · capture and replay

[Capture and replay](trace-replay.svg) comes from [chip_capture_replay](../../test/test_capture_replay_chip.py). [replay.py](../../scripts/figures/replay.py) reads the test's VCD dump and lets sigrok's `uart` decode the recorded and the replayed pin separately. To make the dump, run the test in a copy of `test/` with `make FST= COCOTB_TEST_MODULES=test_capture_replay_chip`; Icarus then writes `tb.fst` as VCD.

## Breakpoint demo

[The run with the monitor](monitor.gif) is a recording of `SCENE=monitor`, with waits cut to 2.5 seconds. [split.py](../../scripts/video/split.py) runs the demo and [split.cjs](../../scripts/video/split.cjs) draws it. `scripts/video/render.sh h5 readme` makes it again.

[Both sides of the edited read](breakpoint.svg) comes from the pins recorded in [demos/breakpoints](../../demos/breakpoints/README.md). [breakpoint.py](../../scripts/figures/breakpoint.py) decodes the bytes from the edges. `python scripts/figures/breakpoint.py demos/breakpoints/build/lines.txt` takes a new recording; without an argument it redraws from the committed `breakpoint.json`.

[From Byte to Code](byte-to-code.svg) is the idea in one picture, before and after. The byte and the line are from the same recording as in the next figure. The gray bars stand for code and are not measured. [byte_to_code.py](../../scripts/figures/byte_to_code.py) draws it, with colors for light and dark.

[Who sent it, and who computed it](who-computed.svg) is one of the 24 bugs of [demos/author](../../demos/author/README.md). The lines and the byte are from its recorded run. [who_computed.py](../../scripts/figures/who_computed.py) draws it.

[The wrong byte and the two lines of C behind it](wire-to-code.svg) come from the session recorded in [demos/wire-to-code](../../demos/wire-to-code/README.md): the clock and data line from the pins, the stacks from GDB's own output. `python scripts/figures/wire_code.py demos/wire-to-code/build/session` takes a new recording; without an argument [wire_code.py](../../scripts/figures/wire_code.py) redraws from the committed `wire_code.json`.

[The same run as a film without sound](minute.gif), 52 seconds, is drawn by [minute.js](../../demos/video/film/minute.js) from [code.json](../../playground/web/code.json) and rendered by [minute.cjs](../../scripts/video/minute.cjs). The website has it as `minute.mp4`.

[One key before and after the chip](usb.svg) comes from the two cables recorded in [demos/usb-break](../../demos/usb-break/README.md). [usb.py](../../scripts/figures/usb.py) decodes the packets from the edges. `python scripts/figures/usb.py demos/usb-break/build/gdb/lines.txt` takes a new recording.

## The chip at work

[The film](die.gif) ([MP4](die.mp4)) shows the finished layout, and each light in it is a net that switched. The website draws the same data live at its top and on its page "Look inside" ([playground/web](../../playground/web)).

**Where it comes from.** The routes are those of the final DEF of `gds` run 51630964140, the frozen layout. The lights are the nets whose value before a clock edge is not the one before the edge ahead of it, in a simulation of the netlist of the same run without delays. The inputs are the pins recorded from chip tests, and in each run all outputs are equal to the recorded ones in every clock.

**What it leaves out.** The 712 nets with `clk` in their name switch in every clock and are not shown. What goes up and down within one clock is not counted, because the simulation has no delays. How fast the light runs along a wire is drawn and not measured. A long hold of the breakpoint is cut in two places, which the waveform marks.

**The colors.** A flip-flop belongs to the block of its register in the Hardcaml source. The netlist kept the names of 4,209 of the 4,414. The others are matched by their values, and the ones that stay unclear get a neutral color. A net between flip-flops belongs to a block if everything it comes from or everything it goes to is in it. The website says how many nets have no single block. The four engines take turns on one pipeline, so its wires have the color of the engine whose turn it is.

**Make it again:**

```bash
bash scripts/livedie/make.sh DATA
```

It needs the DEF and the netlist, which the workflow `live die data` puts on the branch `live-die-data`, the tools of `scripts/check.sh`, Hardcaml, playwright and ffmpeg. [make.py](../../scripts/livedie/make.py) writes `playground/die/`, and [film.cjs](../../scripts/livedie/film.cjs) the still picture, the GIF and the MP4. [flash.py](../../scripts/livedie/flash.py) counts how often a part of the picture blinks: at most three times in any second are allowed.

**What checks it.** [test_die.mjs](../../playground/test_die.mjs) compares the names with the DEF and the lit nets of every clock with the VCD, both read by other code ([check.py](../../scripts/livedie/check.py)). It decodes the waveforms and compares them with the captions. It plants a fault in each and has to notice it. It runs in `playground/test.sh`. [look.cjs](../../scripts/livedie/look.cjs) uses every control in Chromium, Firefox and WebKit.

## Reports and history

[charts.py](../../scripts/figures/charts.py) reads each source directly.

| Figure | Source |
| --- | --- |
| F11 [Slack](timing.svg) | `final/metrics.csv`, worst setup and hold slack by corner |
| F11 [Area](area.svg) | [Yosys reports](../area/), chip area per synthesized module |
| F11 [Mutation](mutation.svg) | [Mutation run](../mutation.md), killed and total mutants |
| F11 [Coverage](coverage.svg) | [Verilator report](../coverage/summary.txt), line and toggle counts |
| F12 [Firmware history](timeline.svg) | [history.py](../../scripts/figures/history.py): `git log rtl-freeze..HEAD` for the commit that added each `.cham` program, the two tags and the opening of the list |
| F12 [Sealed list](sealed.svg) | [history.py](../../scripts/figures/history.py): the state of each protocol by [blind_score.py](../../scripts/blind_score.py) from `docs/evidence/blind.json` |

## Write-up overview figures

[writeup.py](../../scripts/figures/writeup.py) draws these from the committed sources. Run it from the repository root with `PYTHONPATH=tools python3 scripts/figures/writeup.py`. It needs only the Python package in `tools/`.

| Figure | Source |
| --- | --- |
| [Program sizes](programs.svg) | Each program assembled with `chameleon.asm`; words counted per program |
| [Outside judges](judges.svg) | [demos/usb](../../demos/usb/README.md), [demos/jtag-gdb](../../demos/jtag-gdb/README.md) and [demos/ping](../../demos/ping/README.md) |
| [Verification flow](verification.svg) | [PLAN section 7](../PLAN.md), [ai-log.md](../ai-log.md) rulings, [mutation.md](../mutation.md) |
| [One chip, three protocols at the same time](buses.svg) | `scripts/figures/buses.py`, from `buses.json`, recorded by the [SystemVerilog testbench](../../testbench/README.md) |
| [Playground](playground.png) | Screenshot of the I2C example after a full run in Chromium, from `playground/site.py` output |

## Lane reuse

[lane_matrix.py](../../scripts/lane_matrix.py) draws [Lane reuse](lane-matrix.svg) from the assembled programs and the lane registers that the chip tests write. The table is in [lane-matrix.md](../lane-matrix.md). `python scripts/lane_matrix.py` rebuilds both, and `tools/tests/test_lane_matrix.py` fails when they are stale.

