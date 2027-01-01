# First power-up

No chip exists yet. These are the steps for the day it arrives, and on a
[virtual board](../board/README.md) all 38 rows of the self-test already pass.

Run this on a bare Tiny Tapeout demo board with the Chameleon chip installed.
The test overwrites the beginning of program RAM and changes the pin routes.
Disconnect external wiring, turn off input DIP switches and release the buttons.
Use USB for power and the serial console. No jumper wires are needed.

## 1. Prepare the board

Install the [Tiny Tapeout MicroPython firmware](https://github.com/TinyTapeout/tt-micropython-firmware)
for the board revision and shuttle. Use the SDK's RP control mode.
From the repository root on the host computer, copy four files.
Back up any files with these names already on the board.

```sh
python -m pip install mpremote
mpremote fs cp tools/chameleon/host.py :chameleon_host.py
mpremote fs cp bringup/micropython/chameleon.py :chameleon.py
mpremote fs cp bringup/selftest/selftest.py :selftest.py
mpremote fs cp bringup/examples/uart_loop.py :uart_loop.py
mpremote repl
```

Press Ctrl-D for a soft reboot. The SDK normally creates `tt` at the REPL.
If missing, run `from ttboard.demoboard import DemoBoard` and `tt = DemoBoard()`.
Check `tt.shuttle.find('chameleon')` against the shuttle manifest before enabling.
If the project is absent, check the firmware's shuttle selection.

## 2. Select, reset and run

```python
import asyncio, time, chameleon, selftest
from ttboard.mode import RPMode

tt.shuttle.tt_um_vignesh_nagarajan_vn_chameleon.enable()
tt.mode = RPMode.ASIC_RP_CONTROL
tt.uio_oe_pico.value = 0
tt.reset_project(True)
tt.clock_project_PWM(10_000_000)
bus = chameleon.Board(tt)
chip = chameleon.Chameleon(bus)
time.sleep_ms(1)
tt.reset_project(False)
time.sleep_ms(1)
print(asyncio.run(selftest.run(chip)))
```

Expect `HOST ID` to pass with v1 or v2. The final row should say
`HOST_STATUS PASS` and the result should be `True`. Save the table.
To leave the board idle after testing, run these commands even after an interruption.

```python
tt.uio_oe_pico.value = 0
tt.reset_project(True)
tt.clock_project_stop()
```

Repeat step 2 from reset for every run. A deselected project loses state.
Always reload code and configuration after selection.

## 3. Interpret a failure

| Row | What to check |
| --- | --- |
| `AttributeError: What is 'tt_um_...'` in step 2, or an empty list in step 1 | The board reads the name of the shuttle over the UI and UO pins before anything else. One stuck pin there, or a wrong switch, and it finds no project. Check UI0 to UI4 and UO0 to UO6 for shorts. |
| HOST ID | Check project, reset and clock. The test stops before writing on an unexpected ID. UI5 carries MOSI, UI6 SCK and UI7 active-low CS. UO7 carries MISO. |
| UI to UO | The crossbar forwards low, high, low. UO5 inverts UI0. Check input switches and the listed pins. |
| UIO to UO0 | The RP2350 drives just that input. Check UO0 first if many rows fail. |
| UI0 to UIO and pad loop | The RP2350 releases the pin. It reads the ASIC output directly and again through the pad input routed to UO0. Compare both rows to separate drive and return failures. |
| SRAM mismatch | The loader reports the block address. Reset and check that engines are stopped before loading. |
| Engine and IRQ | Each engine inverts its own FIFO word. UO6 must rise on IRQ and fall on sticky clear. |
| Lane loop | Engine 0 sends a framed byte through MODE bit 9. RX finds the start transition and returns the byte. Check engine 0 first. |
| HOST_STATUS | Bit 0 means program memory busy. Bit 1 means a dropped TX write. |

This checks connectivity at a slow clock. It does not qualify 60 MHz timing,
test every SRAM cell or exercise every lane feature. The SPI transport waits
at least 1 microsecond on each half cycle. Keep the project clock running
at 10 MHz or faster for this SDK implementation. The SDK adds overhead.
See the [host timing requirements](../docs/host-interface.md).

## 4. Run a protocol

After the reset sequence in step 2, in place of the self-test call:

```python
import uart_loop
print(asyncio.run(uart_loop.run(chip)))
```

Engine 0 sends `Hello` at 115200 baud on UIO0. Engine 1 and lane 1 both
receive it from that pad, so no wire is needed. Expect two `PASS` rows and
`True`. A serial adapter with its RX on UIO0 shows the same text.

## 5. Load any program

With the files of step 1 on the board, leave the REPL and run this on the host computer:

```sh
python3 bringup/load.py programs/uart_tx/uart_tx.cham
```

[load.py](load.py) first asks the [timing gate](../formal/ontime/README.md) which pin edges can come late and who can cause it. If nobody allowed one of them, it prints the reason with the line of the program and loads nothing:

```text
NOT LOADED. Line 14 of ws2812.cham (out x, 1 side 0 [2]) waits for the host. If that takes too long, the pin edges at lines 14, 15, 18 come late.
```

`--allow host@14` allows that one wait, and `--allow-late` loads whatever the gate says. **The chip itself cannot refuse a program.** It runs what it gets, so this protects only whoever loads with this command. The driver's own `load` asks nobody.

A program of this repository gets the settings and pins of its chip test, for a 60 MHz clock. For your own, give them with `--set`, `--pads` and `--inputs`. The gate checks the same words and settings that are loaded. One program runs at a time, because the chip is reset first. Data that a chip test writes into the memory is not loaded, and load.py says so.

[test_load.py](test_load.py) checks what is refused, with a stand-in for `mpremote`. [test_load_chip.py](test_load_chip.py) runs such a script on the RTL and reads the bytes at the pin. No real board has run it.

## Reuse the driver

Methods that exchange SPI frames are coroutines. Here is a standalone
example after the reset sequence above, in place of the self-test call.
End the function with a blank line at the REPL.

```python
async def example():
    await chip.identify()
    await chip.stop(0, clear=True)
    await chip.load(selftest.ECHO)
    await chip.configure(0, [0, 0x03ff0000, 256, 3])
    await chip.push(0, [0x12345678])
    await chip.start(0)
    print(await chip.pop(0))

asyncio.run(example())
```

Use `chameleon.host.cfg_words` with an assembler configuration to build
the four engine words. `pop` returns all available RX words or an empty
list. `push` rejects a batch that cannot fit. Use `output`, `bidir` and
`inputs` for pin routes. Use `lane(index, offset, words)` for lane settings.
Only ID v2 permits the second CRC preset at offsets 8 through 12.
Use `read` and `write` for other word addresses. The board owns all five
protocol inputs during SPI. Change them with `await bus.inputs(value)`.

## Reproduce in simulation

From the configured WSL worktree, run
`cd test && make COCOTB_TEST_MODULES=test_bringup,test_demoboard_chip`.

[The board test](../test/test_demoboard_chip.py) copies the files that step 1
copies, runs the Python blocks of steps 2 and 4 word for word, and lets the
unchanged driver move the pins of the RTL. [test/demoboard.py](../test/demoboard.py)
stands in for the RP2350 and the SDK. Broken pads must fail their own rows.
With `TT_SDK` set to a checkout of the SDK with its submodule, one more test
runs the SDK's own source on the same pins.

[The older test](../test/test_bringup.py) reassembles both self-test programs
and checks the embedded words. Physical board behavior still needs silicon.
