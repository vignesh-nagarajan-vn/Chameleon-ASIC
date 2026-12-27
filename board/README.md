# A virtual copy of the board

If the chip is made, it will sit on a Tiny Tapeout demo board, next to a microcontroller with MicroPython. The files for that first day are in [bringup/](../bringup/README.md). Here they already run: the real MicroPython on an emulated microcontroller, wired to the simulated chip. All of it is simulation. The short version is in [explainer 28](../docs/explainers/28-the-first-day-rehearsed.md).

```sh
board/fetch.sh && board/build.sh        # others' software by checksum, and the chip
pip install mpremote
python3 board/check.py                  # does what bringup/README.md says, then breaks the board
```

The same board is a page of the website: [playground/board/](../playground/board/). With a netlist in the chip's place it is in [gates/](gates/README.md).

## Which board this is

It is the older board of Tiny Tapeout 6 and later, with an **RP2040**. A new chip would get a board with an RP2350, and I found no emulator for that one which runs this firmware. The two differ in cores, clock and pin numbers. The Python that drives the chip is the same, and it asks the board's software for pins by name.

| Part | What it is |
|---|---|
| MicroPython and Tiny Tapeout's board software | The published file `tt-demo-rp2040-v2.0.4.uf2`, unchanged |
| The files of `bringup/` | The ones in this repository, copied with the real `mpremote` |
| The microcontroller | [rp2040js](https://github.com/wokwi/rp2040js) 1.4.4. [burst.mjs](burst.mjs) runs its common instructions faster |
| The boot ROM | The real one, except its float library and its flash routines, which are JavaScript ([rom.mjs](rom.mjs)). The library may only be used on a real RP2040 or under the GPL |
| The project multiplexer | A counter and a small ROM that answers with a made-up shuttle, `virtual`. The chip has the made-up address 5 |
| The chip | Compiled from the Hardcaml in `hw/src` to JavaScript, as for the rest of the website |

The wires follow the firmware's own table of pins (`GPIOMapTT06`).

## How the two clocks share time

The microcontroller leads. It runs an instruction, and time moves by its cycles at 120 MHz. The chip has its own clock, the PWM output that the script sets to 10 MHz. The chip is brought up to date just before the microcontroller reads a pin or moves one. Between those moments nobody could see a difference.

Most of the time the chip waits. When only its dividers count, the clocks are not computed in full ([to_js.ml](to_js.ml)). Of 298 million clocks in the UART example, 0.3 million are.

On a cloud machine with other work, 48 seconds of the board took 51 seconds in Node. The self-test alone needs 41 seconds of the board's own time.

## Result

- Step 1: `mpremote` copies four files, and after a soft reboot `tt.shuttle.find('chameleon')` finds the chip.
- Step 2: the self-test ends with **38 of 38 rows PASS** and `True`. The commands are taken from the page, word for word.
- Step 4: `uart_loop.py` sends `Hello` and gets it back twice.
- With one pin of `uio` held at 0 V or 3.3 V, or one wire between a `ui` or `uo` pin and the project, the rows that need it fail, and no other. The host's own pins fail `HOST ID`, where the test stops.
- With a `ui` or `uo` pin of the board itself held, the self-test does not start. All projects of a shuttle share these pins, and the board reads the name of the shuttle over them. The commands end with an `AttributeError` that does not mention a pin.

That last point was missing in `bringup/README.md` and is now in its table of failures. I found no fault in the scripts of `bringup/`.

The run also shows how slow the driver is: **about 5 ms for a bit of SPI**, because every write to a port goes through MicroPython code of the board's software. Reading one word takes 0.38 s. Filling the whole program memory would take about three minutes.

## Two devices on the header

[header.mjs](header.mjs) has a TMP102 thermometer and four WS2812B lights. They see the levels of the pins and nothing else. Two scripts in [examples/](examples/) drive them from MicroPython, with programs that the chip already had:

- [thermometer.py](examples/thermometer.py) reads the thermometer over I2C with `i2c_transfer`. It is set to -7.25 degrees and MicroPython prints `-7.25 degrees`. Without the thermometer the script ends without a reading.
- [strip.py](examples/strip.py) puts `ws2812_framebuffer` and four colors into the chip's memory. The chip then repeats them by itself. MicroPython writes one word and one light changes its color. The model measures each pulse and finds none outside the times in the data sheet.

The program words in both scripts are generated. `tools/tests/test_board_examples.py` compares them with the assembler's output.

## A breakpoint on an I2C bus, at the Python prompt

The [breakpoint on a live bus](../demos/breakpoints/README.md) needs Linux, QEMU and GDB in its big demo. On the board it needs a thermometer and a paste. [stopbus.py](examples/stopbus.py) makes the microcontroller the controller of a bus on `uio[0]` and `uio[1]`. The thermometer is on `uio[2]` and `uio[3]`. Only the chip joins the two, with the program `i2c_break` from the library, unchanged. In a browser: [board/#stopbus](https://vigneshnagarajan.me/Chameleon-ASIC/board/#stopbus) runs it by itself.

```text
The controller reads 21.50 degrees.
Breakpoint: device 0x48, register 0, byte 0 of a reading.
The bus stands still, SCL is low. Device 0x48, register 0: the byte is 21.
This is the prompt, and the bus still waits. Now go() lets it run, go(91) changes the byte.
>>> go(91)
The controller reads 91.50 degrees.
```

While the prompt waits, both sides wait too. The chip holds the clock wire low, which I2C allows. `check.py` types the commands, records the four wires and gives them to sigrok's I2C decoder. **On the side of the controller it reads 21, 91, 21, 21. On the side of the thermometer it reads 21 four times.** Then 16 random bytes go the same way: all 16 arrive, and the thermometer still sent 21 each time. The first of the commands is a sleep of 5 seconds, and the bus stood still for 5.7.

![The thermometer sends 21. The clock stands still for 5.7 seconds. MicroPython reads 91.](breakpoint.svg)

[picture.py](picture.py) draws this from the recorded wires. The controller is about 50 lines of Python, because the ones of MicroPython give up after 50 ms by default, and because the script has to look at the chip while the bus waits.

## Any of 1,010 protocols

The [page](../playground/board/) has a menu: ten protocols that exist, or a number from 1 to 1,000 for one that a [random number invented](../docs/random-protocols/README.md). MicroPython loads the program that the compiler wrote. A circuit of [judge/](../judge/README.md), made by Hardcaml for only this protocol, listens to the wire and reads the values. So does the chip's own receiver.

[protocols.py](protocols.py) makes a file for each: the script for the board, and the circuit as JavaScript. The compiled program is unchanged except for its two pins, which are both `uio[0]` here. 73 numbers have no program, because the compiler refuses them as too fast. The page says so.

```sh
python3 board/check.py --quick --keep flash.bin
python3 board/check_protocols.py flash.bin ir_nec lin 9 12      # without names: all 1,010
```

The [workflow](../.github/workflows/board.yaml) tried all of them ([run 52076787614](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52076787614)). **MicroPython loaded 937 programs, and all 937 were read right twice**: by the circuit made from the data sheet, and by the chip's own receiver. The other 73 are the ones that the compiler refused. For 82 programs a pin was broken as well. All 82 were noticed.

## A longer first-day test

The self-test of `bringup/` looks at every pin and little else. [deeptest.py](examples/deeptest.py) runs random programs on all four engines and both lanes, and reads everything back. The self-test notices 21 % of the routed chip's stuck gates, and this test 84 %, in 52 seconds of the board's time. How that was counted is in [gates/](gates/README.md#a-longer-first-day-test).

## How it can fail

| Check | What it compares | Planted fault |
|---|---|---|
| [check.py](check.py) | The printed table with the expected one | Eleven broken pins and wires |
| [check.py](check.py), the header | The printed temperature with the one that was set, and the colors of the lights | No thermometer on the pins |
| [check.py](check.py), the breakpoint | What sigrok reads on both sides of the chip with the bytes that were typed | No thermometer behind the chip. And two readings that nobody changes, which have to be the same on both sides |
| [check_protocols.py](check_protocols.py) | What the script sent with what the circuit and the chip's receiver read | The pin held at 0 V, once for every 12 protocols |
| [test_burst.mjs](test_burst.mjs) | rp2040js with and without the faster path: registers, flags and cycles after every burst, then all of the memory. 2 s of the board, 155 million instructions | One bit in one register |
| [test_chip.mjs](test_chip.mjs) | The chip with and without its shortcut: every register after every stretch, with random pins and bit rates | A bit rate that is 1/256 of a clock off |
| [rom.mjs](rom.mjs) | The float routines gave the same bits as the real ROM for 571 calls. Done once by hand, not in CI | |

The chip in JavaScript is compared with Hardcaml's own simulator and the golden model by `playground/test.sh`.

## What it does not show

- Nothing about a real chip or a real board: voltages, contacts, noise, the speed of the silicon.
- The project clock is 10 MHz, as in `bringup/README.md`, not 60 MHz.
- An RP2350 has other pins and other timing. The board software from version 3 on is not tested here.
- The emulator runs one of the two cores. The firmware uses one.
- A chip that is not selected loses its state here, and wakes up with random registers. A real one could do anything.
