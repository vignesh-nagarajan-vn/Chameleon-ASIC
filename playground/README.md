# The website

The website is the documentation of the chip, with the chip itself in it. Every demo and every document has its own page. The Overview shows the finished layout at work and leads to the page "Find the Line": a memory chip answers 21 where 80 should be, so [which line of C wrote the 21](#which-line-wrote-this-byte)?

## How the site is built

[build.sh](build.sh) compiles the chip and puts all scripts, styles and recordings into `dist/`. [site.py](site.py) makes the pages from them and writes them to `site/`.

| Part | What it is |
| --- | --- |
| [frame.py](frame.py) | The frame of every page: sidebar, "On This Page", previous and next, themes, search index. `GROUPS` is the map of the site. Markdown becomes HTML here, and links between two pages stay on the site. `title_case` writes the subheadings |
| [pages/](pages) | The text of each page with a demo |
| `docs/*.md` | The document pages. They are built from these files, so there is one source |
| [web/frame.js](web/frame.js), [web/frame.css](web/frame.css) | The menu, the theme and the search in the browser. Colors are variables in [style.css](web/style.css), and [theme.js](web/theme.js) gives them to what is drawn on a canvas |

**To add a page**, put a file into `pages/` or name a Markdown file in `GROUPS`, and add it to the map in [test_site.py](test_site.py) and to the paths in the workflow `playground`.

**One figure is part of the page.** [byte-to-code.svg](../docs/images/byte-to-code.svg) takes its colors from the page, so it follows the switch for light and dark, and its halves stand below each other on a phone (`DRAWN` in `frame.py`). Other figures keep their light colors on a light card.

**Old addresses.** The site was one long page until 2026-12-31. A link such as `/#exam`, `?example=i2c` or a shared program goes to its new page by a script in the head of the Overview (`OLD` in `frame.py`).

**One library.** [markdown-it-py](https://github.com/executablebooks/markdown-it-py) (MIT) turns Markdown into HTML at build time. Its version is in [requirements.txt](requirements.txt). The site loads nothing from another server.

`site.py` stops if a link or an anchor leads nowhere, if an id is there twice, if the sealed list does not have its published hash, or if one of its protocols has not passed.

## Pause a bus

The page "Pause a Bus" starts with one recorded transfer of [demos/breakpoints](../demos/breakpoints/README.md). [hero.js](web/hero.js) decodes and draws it from `scripts/figures/breakpoint.json`, the levels of the chip's pins in that run. It is a recording. **Stop it yourself** then runs the same read live on the chip in the page. [Write your own](#write-your-own) runs a program that the visitor writes, and "Run the Chip" has four finished examples.

The site runs the v1.4 chip from `main` (`ID` reads `0x43480002`). The four examples:

| Example | Programs | What it shows |
| --- | --- | --- |
| UART TX | [uart_tx](../programs/uart_tx/uart_tx.cham) | One or two bytes on a chosen `uo_out` pin |
| Hex table | [hex_uart](examples/hex_uart.cham) | v1.4 `LD` table lookup and an `ST` counter the host reads back |
| I2C read | [i2c_transfer](../programs/i2c_controller/i2c_transfer.cham) | Pointer write, repeated START and reads from a target model, with clock stretching |
| Capture, replay | [capture](../programs/capture_replay/capture.cham), [replay](../programs/capture_replay/replay.cham) | A UART line stored with `ST`, read back over SPI and played with `LD` (architecture.md section 7) |

Every example talks to the chip only through its pins: programs load over
the host SPI port, and the page decodes the pads. The Node checks below
passed.

## Run locally

In WSL, source `~/asic/env.sh` and enter the space-free repo checkout.
Use Python 3, Node 26 and the project's OCaml 5.3.0 switch. This machine
has Node in `~/asic/g5/bin`. Add that directory to PATH if needed.

```sh
source ~/asic/env.sh
cd ~/chameleon-h3
export PATH="$HOME/asic/g5/bin:$PATH"
playground/build.sh
playground/test.sh
pip install -r playground/requirements.txt
python3 playground/site.py
python3 playground/serve.py playground/site 8783
```

With the server running, two more tests use the site in a real browser. They need Playwright. `BROWSER=firefox` or `webkit` takes another one, and a second argument runs one part.

```sh
node playground/test_site.cjs        # old addresses, menu, search, themes, contrast, widths
node playground/test_page.cjs        # every demo
```

Open [the local page](http://127.0.0.1:8783/). Serve the directory over
HTTP so the browser can fetch the program and start the module worker.
The first simulation starts automatically. Pick an example above the
settings, or open it directly with `run-the-chip.html?example=hex`, `i2c` or `capture`.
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

**Speed.** The examples load their programs over the real host port at
5 MHz, 384 clocks per word. A first run takes about a second, and later
ones a few tenths, because the browser compiles the chip's code while it
runs. The live breakpoint has reached 300,000 clocks per second in Node.

## Which line wrote this byte

The visitor chooses a byte on the bus. The page shows the line of C behind it, the call stack and the variables of that moment. The button goes from the wrong byte back to the write that caused it, and then to a run of the repaired program.

All of it is a recorded run of [demos/wire-to-code](../demos/wire-to-code/README.md) on Zephyr's I2C driver. [code.json](web/code.json) has every level on the wires, the bytes that sigrok read from them, and what GDB answered at each byte. [export.py](../demos/wire-to-code/export.py) writes it, and nothing in it is typed by hand. The page cuts the pauses between the bytes, and says so. It writes its sentences from the recorded numbers.

```sh
bash demos/wire-to-code/run.sh export export-fixed          # records again, and compares with the page
python3 demos/wire-to-code/export.py demos/wire-to-code/build --write
node playground/preview.cjs                                 # the picture for links, needs playwright
```

The first command is part of the `demos` workflow. It fails if GDB names another line, call or variable than the page. Clock counts and the place inside the wait loop differ from run to run and are not compared.

[code.js](web/code.js) makes the text of the page without a browser, so [test_code.mjs](test_code.mjs) can check it for every byte. [preview.png](web/preview.png) is drawn from the same recording by the same code. It is what a shared link shows, and what the page shows without JavaScript.

### Bugs that others made

On "Real Bugs", a visitor can choose one of three bugs that Zephyr had already fixed: an LED that stays on, a sensor that does not average, a clock with a wrong year. The wrong byte comes first. Then the visitor may guess the line, Chameleon names it, and the last step shows what the real fix changed, with a link. The LED is a miss by the strict score of [demos/real-bugs](../demos/real-bugs/README.md), and the page says so.

[bugs.js](web/bugs.js) and one file for each bug load on their page. The other two load on the click. [realbugs.py](realbugs.py) makes the files from the recordings of the demo and adds the whole function around each line. Its sentences about what the user saw are written by hand, from the message of each fix. [test_code.mjs](test_code.mjs) compares every line, level and byte with the recording.

```sh
bash demos/real-bugs/run.sh lp5562 2smpb_02e pcf8563 && python3 demos/real-bugs/export.py lp5562 2smpb_02e pcf8563
python3 playground/realbugs.py demos/real-bugs/build      # needs gh, for the subject of each fix
```

"Who Computed It?" has its own script: [who.py](who.py) takes three bugs of [demos/author](../demos/author/README.md) where the call stack does not show the repaired line, and [who.js](web/who.js) draws them with the functions of `code.js` and `bugs.js`. [test_code.mjs](test_code.mjs) compares every step with the saved answers of the exam.

```bash
python3 playground/who.py      # after bytes.py and run.py in demos/author/exam
```

### The film without sound

[minute.js](../demos/video/film/minute.js) draws the same run as a film of 52 seconds, from the same `code.json`. [minute.cjs](../scripts/video/minute.cjs) renders it: `minute.mp4` and its still for the website, and [minute.gif](../docs/images/minute.gif) for the README. The page loads the film only when a visitor presses play.

```sh
node scripts/video/minute.cjs FFMPEG        # needs playwright and an ffmpeg
node scripts/video/minute.cjs check         # part of test.sh: fails if the film is older than its data
```

## 37 protocols I did not pick

[exam.js](web/exam.js) replays how the rules cut 130 decoders down to 37, and
how those passed. `site.py` writes the names, classes and order from
`docs/prereg/list.txt` and the results from `docs/prereg.md` into the page. It
stops if the hash is not the published one or if a protocol has not passed.

A name runs the protocol's program on the chip in the page. The input pins come
from a recording of one of its chip tests, which passed on the RTL. The page
compares all 24 output pins (`uo_out`, `uio_out`, `uio_oe`) with the same
recording on every clock, and draws the pins that move.

**The inputs are a recording.** They play back the same whatever the chip does.
The menu **Program** takes one instruction out: a `nop` goes to its address over
the recorded SPI upload. The page then says at which clock the outputs first
differ, or that this test does not need the line. The other side of the wire does
not react to the change. So this shows that the comparison can fail, and not what
a changed program would do on a real bus. For that there is
[the editor](#write-your-own), where the visitor sets the inputs.

[record.py](record.py) makes the recordings. It runs each test unchanged under
Icarus, from a copy of `test/`, `src/`, `programs/` and `tools/`, with
[record.v](record.v) as a second top module that writes every pin on every
rising clock edge. A test that fails, or that resets the chip a second time,
gives no recording. No negative control is used. For most protocols it is the
first test in the file, so the other role of a protocol is not on the page.
[recording.py](recording.py) describes the format. The 37 files hold 4,447,499
clocks in 56 KB, and the page loads one only when its name is chosen, with the
sources of its programs.

```sh
PYTHONPATH=tools python3 playground/record.py            # all, about 6 minutes on four cores
PYTHONPATH=tools python3 playground/record.py --check i2s   # compare with the file
```

MISO is masked where Verilog calls it unknown, and only MISO. That happens on 30
clocks, in `modbus` (12) and `usb_power_delivery` (18). The SPI port fetches one
word ahead, so after the last bit of a memory read MISO shows the first bit of
the next word, which nobody wrote. The host does not sample it.

The build stops if a recording does not load the program that is in `programs/`
today. Run `record.py` for that protocol again.

## Listen to real devices

Five recordings from the [sigrok project](https://sigrok.org/wiki/Example_dumps), made by people with real devices and a logic analyzer: a phone charger that negotiates with a laptop, a caliper, a key fob, a remote control and a TV. The page plays each one into the pins of the chip, and [devices.mjs](devices.mjs) turns the words of the program into a sentence. [recordings.md](../docs/recordings.md) has all 416.

[devices.py](devices.py) writes [devices.json](devices.json): the edges, what the host writes into the chip, and the words that the Verilated RTL gave back. It stops if sigrok reads the recording in another way. [test_devices.mjs](test_devices.mjs) plays the five into the chip in JavaScript and compares the words. As a control it turns two recordings over, and the words must differ.

A clock takes about a microsecond here, 60 times as long as in the chip. So four of the five play 10 or 20 times as fast, with the program's clock divider scaled to match. The charger plays at the real speed of its wire. Its recording also has the GoodCRC receipts of both devices. They are taken out, because the chip sends its own.

```sh
PYTHONPATH=tools python3 playground/devices.py --check      # needs Verilator, downloads the recordings
```

## Invent a protocol

The visitor types any words. Their hash picks a protocol, by the rules of [random protocols](../docs/random-protocols/README.md). The page compiles its data sheet, loads both programs into the chip and connects the output to the input: engine 0 sends two frames, engine 1 hears them. The page says that it worked only if every chip on the wire is the one that the data sheet wants, and if the receiver reports the same values. A number from 1 to 1000 brings back one of the thousand protocols of the test.

The programs come from [invent.mjs](invent.mjs) and the data sheets from [sheet.mjs](sheet.mjs). Both are ports of the Python in [tools/chameleon/protogen](../tools/chameleon/protogen/__init__.py). [test_invent.py](test_invent.py) compares them for 600 protocols: the same data sheets, the same chips and the same words of program. The chip in JavaScript then speaks 24 of them.

A frame of a slow line would take minutes here. So a line slower than 400,000 chips a second plays at that speed, and the page says so.

## Let two protocols talk

The same for two protocols, with the chip between them: engine 1 hears the first, engine 2 moves the bits, engine 0 says them in the second ([rules and results](../docs/translator/README.md)). [translate.mjs](translate.mjs) is a port of [translate.py](../tools/chameleon/protogen/translate.py). [test_translate.py](test_translate.py) compares 300 translators, word for word, and the chip in JavaScript runs those of the first 16 that fit.

## Write your own

The visitor edits or writes a `.cham` program, presses **Run**, and the chip in
the page executes it. This is a simulation of the Hardcaml source, clock by
clock. Nothing is assembled in advance and nothing leaves the browser.

1. [asm.mjs](asm.mjs) assembles the text. It is a port of
   [asm.py](../tools/chameleon/asm.py) and [isa.py](../tools/chameleon/isa.py)
   with no dependencies. An error names its line.
2. [try.mjs](try.mjs) loads the words through the host SPI pins, routes engine 0
   to the pads `uio[7:0]`, writes the settings and the TX words, and starts the
   engine. While it runs, the host polls the FIFOs over SPI as a real one would.
3. The page draws every pin that somebody drives and lists the RX words.
   [signals.mjs](signals.mjs) reads a pin as UART, SPI or pulse lengths.
4. If nothing happened, the page says why: which line the engine waits at and
   for what, that no pin became an output, that there were no TX words.

The visitor sets the clock divider, the pin bases, the shift directions,
autopull and autopush, the TX words, and a signal for any input pin: a bit
pattern, a UART line, or a wire to another pin. **Other registers** writes any
address, for example a lane.

| Start | Source | What to try |
| --- | --- | --- |
| UART | [uart_tx](../programs/uart_tx/uart_tx.cham) | Three one-click edits: add a parity bit, send the highest bit first, wait for a ready line |
| SPI | [spi_controller](../programs/spi_controller/spi_controller.cham) | A wire from MOSI to MISO returns what it sends |
| UART receiver | [uart_rx](../programs/uart_rx/uart_rx.cham) | Change the text on the input pin |
| Race | [race.cham](examples/race.cham) | A made-up protocol that no standard describes. Its pulse shapes are a table at the end of the program |
| Square wave | [square.cham](examples/square.cham) | The smallest one |

**Copy link** puts the program and all settings into the part of the address
after `#`, compressed. A browser does not send that part to a server. A program
from a link is checked against the same limits as one that is typed.

**Can an edge come late?** Below the program the page says what the
[timing gate](../formal/ontime/README.md) found for each of these starts, with
the settings of the editor. Two of them have a wait that nobody allowed: SPI at
line 13 and Race at line 11. [firmware.py](firmware.py) asks the gate when the
site is built. The gate is Python and does not run in the page. So after a
change of the source or of an engine setting the page says "not checked". It
runs the program in any case, as the chip would.

**Limits.** One program runs, on engine 0. A second engine, or two engines
on one bus, needs the Python tools. A program has at most 1,024 words, a run at
most 5 ms of the chip's time (300,000 clocks) and 256 TX words. The run is in a
worker, so an endless loop does not block the page, and **Stop** ends it. The
input signals are fixed before the run. Only a wire reacts to the program. The
host reads the RX FIFO over SPI every few hundred clocks, so a program that
pushes faster than that stalls or loses words, as it would on a board with this
host. A pin that nobody drives reads as the chosen pull.

A page loads only the scripts that it needs, and `test_site.cjs` checks this for 13 pages.
[try.js](web/try.js) fetches the editor on "Write a Program".

## Stop it yourself

"Pause a Bus" plays a recorded transfer of
[demos/breakpoints](../demos/breakpoints/README.md). **Stop it yourself**
runs the same program on the chip in the page. The bus stops, the visitor
types a byte, and the transfer goes on with it, or stops again one byte later
(`stepi`). [wire.mjs](wire.mjs) loads
[i2c_break](../programs/i2c_break/README.md) through the host pins, sets the
breakpoint, and models a bus controller and a sensor from the I2C
specification. There is no GDB and no Linux in the page: it sends the same
register writes as the demo's GDB stub.

The crossbar routes the engine's inputs to `ui_in[3:0]` here, not to
`uio_in`. The chip holds the bus for at least 0.35 ms of its own time.
How long the visitor thinks is not simulated.

## Stop a command

Further down, the visitor types a command for a serial line. It waits in the
chip, and any of its letters can be changed before the first one gets out.
[serial.mjs](serial.mjs) runs [uart_break](../programs/uart_break/README.md)
between two UART models, and [serial.js](web/serial.js) draws the line on both
sides. This is a second copy of the chip. It starts when the visitor scrolls
there. In [demos/serial-break](../demos/serial-break/README.md) two Linux
machines and a stock GDB do the same.

## What runs

[The build](build.sh) stages the current `hw/src` library and Dune
project in a temporary directory. [to_js.ml](to_js.ml) calls the same
[Chip.create](../hw/src/chip.ml) as [the generator](../hw/bin/generate.ml).
It selects the existing [behavioral SRAM](../hw/src/prog_mem.ml) in place
of the IHP macro, resets the chip and selects the design. Each call to `step`
drives `ui_in` and `uio_in`, advances the whole chip by one clock and returns
`uo_out`, `uio_out` and `uio_oe` in one number.

**The chip as JavaScript.** [js_backend.ml](js_backend.ml) is a small
Hardcaml backend. It walks the circuit that Verilog generation starts from
and prints straight-line JavaScript on 32-bit integers. Until Dec 23 the
page ran Hardcaml's own simulator through js_of_ocaml, at 1,000 to 2,500
clocks per second. That is too slow to touch: the live breakpoint would
have taken minutes.

A new simulator needs its own proof. [fuzz.ml](fuzz.ml) makes random
circuits with all operators, widths up to 80 bits, registers and memories,
and compares every signal with Cyclesim on every clock. It found one bug,
in a form that the chip does not use. I then broke 15 rules of the backend
one at a time, and the fuzzer caught all 15. Comparing only the chip's pins
had missed five of the first 13, which is why the fuzzer exists.

The backend cuts the chip into functions of at most 4,000 characters. With
16,000, the page stood still for 1 to 2 seconds in 29 of 153 long runs in
WebKit, although the chip runs in a worker: the last compiler of WebKit was
busy with one large function, and everything waited for it. With that compiler
off, or with the smaller functions, it did not happen again (0 of 59 and 0 of
101 runs, on 2027-01-01), and the chip runs about twice as fast there.

[The Python build step](firmware.py) uses the repo assembler and host
helpers to encode the programs and the configuration frames. [The
worker's driver](simulate.mjs) clocks SPI in mode 0 at six clocks per
half-period. It loads SRAM, sets both pin bases to the selected pin,
fills the FIFO and starts engine 0. It decodes the measured TX pin at bit
centers and checks the payload. The time axis uses the target 60 MHz chip
clock. This is a cycle simulation with no routed delays. The source
listing of these examples is read-only. [Write your own](#write-your-own)
has the editor.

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

`playground/test.sh` runs everything below at the same time, in about a minute
on four cores.

| Test | Compares | With |
| --- | --- | --- |
| [fuzz.ml](fuzz.ml) | 500 random circuits, every signal and clock | Cyclesim |
| [test_chip.py](test_chip.py) | The chip under random code, settings and traffic on all 13 input pins, every output and clock | Cyclesim ([replay.ml](replay.ml)) |
| [test_examples.py](test_examples.py) | The examples on the page | Cyclesim, the golden model, sigrok |
| [test_trace.py](test_trace.py) | The UART example's pin | The golden model |
| [test_replays.py](test_replays.py) | The 37 recorded chip tests: every output and clock, the SPI words, and that a bent bit or a missing instruction is noticed | The recordings of the Verilog under Icarus |
| [test_code.mjs](test_code.mjs) | The opening: for each of the 14 recorded bytes, the line of C in the recording and in the three places where the page shows it. The levels decode to the same bytes | The lines, read from the program by hand |
| [test_hero.mjs](test_hero.mjs) | The recorded and the live breakpoint: the sensor's byte on one side, the new one on the other. The same for seven commands on the serial line | The bytes that were set |
| [test_asm.py](test_asm.py) | The JavaScript assembler: words, settings and error messages | `asm.py` |
| [test_try.py](test_try.py) | Programs of the editor through the page's own runner, every output and clock. The page's decoders and its explanations | Cyclesim, the golden model, sigrok, an independent receiver for Race |
| [test_site.py](test_site.py) | The built site: every link, the title case of every subheading, the frame, the search, and that no note of a demo and no paragraph of a document is missing | A second map and a second set of rules, written by hand, and planted faults |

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

### The editor

[test_asm.py](test_asm.py) gives both assemblers the same input and compares
words, labels, settings and the full text of every error:

| Input | Cases |
| --- | ---: |
| Every `.cham` file in the repository | 109 files, 6,588 words |
| Random changes to those files | 6,000 sources: 2,289 accepted, 3,711 refused |
| Hand-written edge cases | 308 |

It then breaks the port in 28 ways, one at a time, and expects a difference each
time. All 28 are caught. The port keeps the odd habits of `asm.py`: `mov x, :: y`
is accepted with a space after `::` and refused with a tab. In one case the two
differ on purpose. On a line with only a delay or a side value, such as `[3]` or
`side 1`, `asm.py` stops with a Python `IndexError`. The port refuses the line
with a normal error that names it.
`test_asm.py SEED` draws other random sources.

[test_try.py](test_try.py) runs 21 programs through the page's runner: the
starting programs, each one-click edit, and more settings. Every clock equals
Cyclesim, and the golden model agrees on 270,168 clocks of the engine's pins.
The page's UART and SPI decoders equal sigrok's on 300 made-up lines, 122 of
them damaged. 32 faulty or silent programs must each give the right reason. The
largest job, 706,176 clocks with the upload, takes 2.8 s in Node.

[test_page.cjs](test_page.cjs) checks the page in a real browser with Playwright. It
is not part of `test.sh` or CI:

```sh
node playground/test_page.cjs http://127.0.0.1:8783/
BROWSER=firefox node playground/test_page.cjs http://127.0.0.1:8783/      # or webkit
```

It covers the first load, the menu at 17 widths, all starting programs and edits at desktop and phone
width, mistakes, the longest run, **Stop**, links, a pass by keyboard only with
reduced motion, all 37 recorded protocols, and the older sections of the page. It
passed in Chromium, Firefox 162 and WebKit (Safari's engine) on 2026-12-27, and so did
the page of the virtual board. Firefox runs the chip several times slower. No real
phone and no real Safari was tested.

### The recordings

[test_replays.py](test_replays.py) gives the recorded inputs to the compiled chip
through the page's own module. All 4,447,462 compared clocks agree on all outputs,
but for the 30 masked ones. One output bit bent in the middle of a recording is
one difference at its clock, in all 37. In all 37 one of the first instructions,
taken out, shows on the pins. The slowest recording (`swim`, 390,236 clocks) takes
3.6 s in Node. In Chromium the middle one takes 0.9 s and the slowest 2.8 s.

## Site and Pages workflow

[site.py](site.py) assembles one static site: the playground at the root
and the write-up figures from [docs/images](../docs/images/) under
`images/`, with an index page that takes each figure's title from that
folder's README. The playground header links to it.

```sh
python3 playground/site.py            # writes playground/site
python3 playground/serve.py playground/site 8784
```

[The workflow](../.github/workflows/playground.yaml) runs on pushes to
`main` that touch the playground, `hw/`, `programs/`, the tools or the
figures, and on manual dispatch. It builds the bundle, runs
`test.sh`, assembles the site and uploads it as the Pages artifact.
It asks the GitHub API whether Pages is enabled with GitHub Actions as its
source. Only then does the deploy job run; until the owner turns Pages
on, it is skipped and the workflow stays green. The `viewer` job in
`gds.yaml` stays disabled. It deploys the layout viewer to the same Pages
site, so turning both on would make them overwrite each other.

## The recorders of the video

`scripts/video/site.cjs` and `playground.cjs` were written for the one long page. They were not changed, because another session makes the film.

- `site.cjs` takes an address: `node scripts/video/site.cjs https://vigneshnagarajan.me/Chameleon-ASIC/pause-a-bus.html` still clicks, types and takes its four pictures. Its first picture is then the top of that page and no longer the opening of the site.
- `playground.cjs` opens `playground/dist`, which has no pages now. It needs `playground/site`, with `write-a-program.html`, `run-the-chip.html`, `37-protocols.html` or `pause-a-bus.html` for what it records, and its style rules name parts of the old page.
