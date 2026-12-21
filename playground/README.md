# Chameleon in the browser

**H3 status, 2026-12-21.** The JavaScript build runs the chip from
`a8d789d` (interface version 1, including B-01). The browser loaded
`uart_tx` and decoded `55 A3` at 1 Mbaud on `uo_out[4]`. A second run
sent `4B` at 500,000 baud on `uo_out[5]`. The Node comparison passed
all 10,210 pad samples. Rebuild and rerun it on the v1.4 checkout.
GitHub Pages remains off. No RTL changes are needed.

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
The first simulation starts automatically. Change the hex bytes, baud
rate or output pin and press **Run simulation**. The two-word FIFO holds
one byte per word. The example accepts one or two bytes.

Select a decoded byte to see its start bit, eight data bits in wire
order and stop bit. Move over the trace or focus it and use the arrow
keys to read a clock. **Host SPI** shows the FIFO write. Download the CSV
for all clocks after reset, including the program upload. The sampled
`ui_in` and `uo_out` fields are unsigned decimal bytes.

## What runs

[The build](build.sh) stages the current `hw/src` library and Dune
project in a temporary directory. It compiles [the adapter](chip_js.ml)
with js_of_ocaml. The adapter calls the same
[Chip.create](../hw/src/chip.ml) as [the generator](../hw/bin/generate.ml).
It selects the existing [behavioral SRAM](../hw/src/prog_mem.ml) in place
of the IHP macro. It applies the asynchronous Cyclesim reset, selects the
design and holds the bidirectional inputs low. Each call to `tick` drives
`ui_in`, advances the whole chip by one clock and reads `uo_out`.

[The Python build step](firmware.py) uses the repo assembler and host
helpers to encode [uart_tx](../programs/uart_tx/uart_tx.cham) and the
configuration frames. [The worker's driver](simulate.mjs) clocks SPI in
mode 0 at six clocks per half-period. It loads SRAM, sets both pin bases
to the selected pin, fills the FIFO and starts engine 0. It decodes the
measured TX pin at bit centers and checks the payload. The time axis uses
the target 60 MHz chip clock. This is a cycle simulation with no routed
delays. The source listing is read-only. The page ships one program.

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

## Manual workflow

[The workflow](../.github/workflows/playground.yaml) lists the complete
OCaml dependencies for a fresh switch. It runs only on manual dispatch.
It builds, benchmarks, tests and uploads the Pages artifact.
Leave **deploy** unchecked until the owner enables Pages with GitHub
Actions as its source. Deployment publishes the site at the project root.
Coordinate with the layout viewer before sharing that URL. The workflow
has not been dispatched.
