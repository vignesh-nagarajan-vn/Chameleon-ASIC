# Chameleon in the browser

The page opens with one recorded transfer of [demos/breakpoints](../demos/breakpoints/README.md). [hero.js](web/hero.js) decodes and draws it from `scripts/figures/breakpoint.json`, the levels of the chip's pins in that run. It is a recording, not a live simulation. The live chip is below it.

**H3 status, 2026-12-21 (evening).** The JavaScript build runs the v1.4
chip from `main` (`ID` reads `0x43480002`). The page has four examples:

| Example | Programs | What it shows |
| --- | --- | --- |
| UART TX | [uart_tx](../programs/uart_tx/uart_tx.cham) | One or two bytes on a chosen `uo_out` pin |
| Hex table | [hex_uart](examples/hex_uart.cham) | v1.4 `LD` table lookup and an `ST` counter the host reads back |
| I2C read | [i2c_transfer](../programs/i2c_controller/i2c_transfer.cham) | Pointer write, repeated START and reads from a target model, with clock stretching |
| Capture, replay | [capture](../programs/capture_replay/capture.cham), [replay](../programs/capture_replay/replay.cham) | A UART line stored with `ST`, read back over SPI and played with `LD` (architecture.md section 7) |

Every example talks to the chip only through its pins: programs load over
the host SPI port, and the page decodes the pads. The Node checks below
passed. GitHub Pages remains off. No RTL changes are needed.

## Run locally

In WSL, source `~/asic/env.sh` and enter the space-free repo checkout.
Use Python 3, Node 26 and the project's OCaml 5.3.0 switch. This machine
has Node in `~/asic/g5/bin`. Add that directory to PATH if needed.

```sh
source ~/asic/env.sh
cd ~/chameleon-h3
export PATH="$HOME/asic/g5/bin:$PATH"
# Once, if these are missing from the project switch
opam install js_of_ocaml.6.5.0 js_of_ocaml-compiler.6.5.0 zarith_stubs_js.v0.17.0
playground/build.sh
node playground/bench.cjs
playground/test.sh
python3 -m http.server 8783 --bind 127.0.0.1 --directory playground/dist
```

Open [the local page](http://127.0.0.1:8783/). Serve the directory over
HTTP so the browser can fetch the program and start the module worker.
The first simulation starts automatically. Pick an example above the
settings, or open it directly with `?example=hex`, `i2c` or `capture`.
Change the settings and press **Run simulation**. In the UART example
the two-word FIFO holds one byte per word, so it accepts one or two bytes.

Select a decoded byte to see its start bit, eight data bits in wire
order and stop bit. Move over the trace or focus it and use the arrow
keys to read a clock. **Host SPI** shows the FIFO write. Download the CSV
for all clocks after reset, including the program upload. The `ui_in`,
`uo_out`, `uio_out` and `uio_oe` fields are unsigned decimal bytes.

The I2C and capture examples use a multi-line view. In the I2C view, long
stretches where neither line changes (the host polling the FIFOs) are
folded to a narrow band marked with their length in clocks. The capture
view aligns the sent line, the stored samples and the replayed line on
their first start bit.

**Runs take a while.** The examples load their programs over the real host
port at 5 MHz, 384 clocks per word, and the simulator runs about 1,700
clocks per second in headless Chromium in the cloud container. Measured
there, with the progress shown on the page:

| Example | Clocks | Chromium |
| --- | ---: | ---: |
| UART TX, `55 A3` | 7,684 | 4.4 s |
| Hex table, `BEEF 2026` | 23,304 | 13.3 s |
| I2C read, 2 bytes | 25,720 | 14.6 s |
| Capture, replay, `Hi` | 29,586 | 16.2 s |

## What runs

[The build](build.sh) stages the current `hw/src` library and Dune
project in a temporary directory. It compiles [the adapter](chip_js.ml)
with js_of_ocaml. The adapter calls the same
[Chip.create](../hw/src/chip.ml) as [the generator](../hw/bin/generate.ml).
It selects the existing [behavioral SRAM](../hw/src/prog_mem.ml) in place
of the IHP macro. It applies the asynchronous Cyclesim reset, selects the
design and holds the bidirectional inputs low. Each call to `tick` drives
`ui_in`, advances the whole chip by one clock and reads `uo_out`.

The adapter also exports `step`, which returns `uo_out`, `uio_out` and
`uio_oe` in one number for the examples that use the bidirectional pins.

[The Python build step](firmware.py) uses the repo assembler and host
helpers to encode the programs and the configuration frames. [The
worker's driver](simulate.mjs) clocks SPI in mode 0 at six clocks per
half-period. It loads SRAM, sets both pin bases to the selected pin,
fills the FIFO and starts engine 0. It decodes the measured TX pin at bit
centers and checks the payload. The time axis uses the target 60 MHz chip
clock. This is a cycle simulation with no routed delays. The source
listing is read-only.

The other examples share [a host driver](host.mjs) that also reads frames
from MISO, and live in [examples.mjs](examples.mjs):

- **Hex table.** Engine 0 pulls a 16-bit word, takes four digits with
  `out x, 4`, looks each one up with `ld y, [x + digits]` and shifts it
  out at four ticks a bit. After each word, `ld`, `add` and `st` count it
  in the `printed` word. The host reads that word through the program
  memory window. The page checks the text and the count.
- **I2C read.** Engine 1 drives `uio[1:0]` open drain (the reset
  crossbar map). A target model in the worker, written from the I2C
  specification, resolves the bus every clock and feeds it back on
  `ui_in[1:0]`. Its memory holds a line of text. It stretches SCL for 80
  clocks before each byte it sends. The host writes one TX word per byte,
  as `chameleon.host.i2c_transfer_write` and `_read` encode them, and polls
  `FIFO_STATUS`. The page checks every RX word against the target memory.
- **Capture, replay.** Engine 2 runs `capture.cham` on `ui_in[0]` and
  raises `HOST_IRQ` when the buffer at `0x200` is full. The host reads
  the buffer, then engine 0 replays it on `uo_out[0]` with `replay.cham`.
  The page checks that the sent line, the stored samples and the replay
  all decode to the same bytes.

## Measurement and regression

[bench.cjs](bench.cjs) measured **2,555 simulated clocks/s** in WSL
Ubuntu with Node v26.15.1, Hardcaml v0.17.1 and js_of_ocaml 6.5.0.
One SPI ID read warms the simulator. Five more reads each take 792 clocks.
The rates were 2,508, 2,555, 2,508, 2,635 and 2,814 clocks/s.
The median excludes circuit construction. Each read returned `0x43480001`.
Browser performance varies. The page uses a Web Worker and plain HTML.

[test_trace.py](test_trace.py) runs the browser bundle under Node and
compares the output with [the golden model](../tools/chameleon/model.py).
The model begins at engine start. Aligning the first driven high removes
the SPI setup offset. Every sample from there through the final idle
period must agree. This does not compare the SPI transaction itself.

| Payload | Baud | Output | Matching clocks |
| --- | ---: | --- | ---: |
| 55 A3 | 1,000,000 | uo_out[4] | 1,320 |
| 00 FF | 500,000 | uo_out[0] | 2,640 |
| 4B | 115,200 | uo_out[5] | 6,250 |

[test_examples.py](test_examples.py) runs the other three examples with
the same bundle under Node ([example.mjs](example.mjs)) and judges them
outside the page:

| Case | Judge | Clocks |
| --- | --- | ---: |
| Hex `BEEF 2026`, 1 Mbaud | Golden model on all 5,520 pad clocks; counter 2 | 23,304 |
| Hex `00A5`, 250,000 baud | Golden model on all 11,520 pad clocks; counter 1 | 28,920 |
| I2C, register `00`, 2 bytes | sigrok `i2c`: 13 events, `Ch` read | 25,720 |
| I2C, register `FE`, 3 bytes (pointer wraps) | sigrok `i2c`: 15 events | 28,000 |
| Capture `Hi` | sigrok `uart` on the sent line, stored samples and replay | 29,586 |

`playground/test.sh` runs both checks, about 2.5 minutes in Node 22.
Node 22 in the cloud container measured 1,247 clocks/s with
[bench.cjs](bench.cjs) on the v1.4 chip.

## Site and Pages workflow

[site.py](site.py) assembles one static site: the playground at the root
and the write-up figures from [docs/images](../docs/images/) under
`images/`, with an index page that takes each figure's title from that
folder's README. The playground header links to it.

```sh
python3 playground/site.py            # writes playground/site
python3 -m http.server 8784 --bind 127.0.0.1 --directory playground/site
```

[The workflow](../.github/workflows/playground.yaml) runs on pushes to
`main` that touch the playground, `hw/`, `programs/`, the tools or the
figures, and on manual dispatch. It builds the bundle, runs the benchmark
and both checks, assembles the site and uploads it as the Pages artifact.
It asks the GitHub API whether Pages is enabled with GitHub Actions as its
source. Only then does the deploy job run; until the owner turns Pages
on, it is skipped and the workflow stays green. The `viewer` job in
`gds.yaml` stays disabled. It deploys the layout viewer to the same Pages
site, so turning both on would make them overwrite each other.
