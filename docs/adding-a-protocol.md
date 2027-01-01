# Adding a protocol

A new protocol is a program and a test. The chip does not change. This page takes you from a plain Ubuntu machine to a new protocol that passes at the chip's pins. You need no OCaml: the chip's Verilog is in the repository. Every result here is a simulation.

Steps 1 to 6 build a small example that is not in the library. [Your own protocol](#your-own-protocol) then says what to change. Run every command from the top folder of the clone.

## 1. Install

```bash
sudo apt update
sudo apt install git make python3-dev python3-venv iverilog verilator
git clone https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC
cd Chameleon-ASIC
python3 -m venv ~/chameleon-venv
source ~/chameleon-venv/bin/activate      # again in every new terminal
pip install -r test/requirements.txt hypothesis
python3 scripts/check_jobs.py --no-ocaml --only uart_rx
```

The path of the clone must have no spaces, and the clone must be a full one: with `--depth 1` two checks in step 6 fail (`blind`, and two tests of `pytest`), and say only that a page is stale. The last command takes under a minute. It runs one protocol's test on the chip's Verilog and ends with `1 of 1 jobs passed`.

## 2. Write the program

The example reads an HX711 ([datasheet](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/Avia-Semicon-Xiamen-HX711_C43656.pdf)), a converter for load cells with two wires. The sensor pulls DOUT low when a result is ready. The chip sends clock pulses on SCK, and the sensor puts out one bit after each rising edge, highest bit first. After 24 bits, a 25th pulse starts the next conversion. SCK must be high for 0.2 to 50 us and low for at least 0.2 us.

```bash
mkdir programs/hx711
cat > programs/hx711/hx711.cham <<'END'
; Reads an HX711 load cell converter: 24 bits, highest first, then a 25th
; clock pulse that starts the next conversion (channel A, gain 128).
; Engine pin 0 is SCK (output), engine pin 1 is DOUT (input).
; RX word: the result in bits 23:0. No TX words.
; Config: DIV 0x780 (one tick is 0.5 us), SIDE_BASE 0, IN_BASE 1, IN_RIGHT 0.
.program hx711
.side_set 1
    set pindirs, 1, 1  side 0       ; drive SCK, low
.wrap_target
    wait 0 pin 1       side 0       ; DOUT low: a result is ready
    set x, 23
bit:
    nop                side 1 [1]   ; SCK high for 2 ticks, the sensor sets DOUT
    in pins, 1         side 0       ; SCK low for 2 ticks, take the bit
    jmp x--, bit
    nop                side 1 [1]   ; 25th pulse: DOUT goes high
    push block         side 0       ; may wait for the host, with SCK low
.wrap
END
```

- One instruction takes one tick. `[1]` adds one tick. `ld` and `st` take two.
- `side 1` sets the side-set pin in the same tick as the instruction.
- After `.wrap` the program goes on at `.wrap_target`.
- `jmp x--` with X = 23 runs the loop 24 times.
- `wait`, `pull block` and `push block` can stall. Put them where the bus may rest.

[isa.md](isa.md) has every instruction. Section 5 is the syntax, and the top of [asm.py](../tools/chameleon/asm.py) has the full grammar.

Assemble it. This prints the 8 words, or the line with the error:

```bash
(cd tools && python3 -m chameleon.asm ../programs/hx711/hx711.cham)
```

## 3. Try it on the model

The golden model is the chip's reference in Python. It answers in under a second. Here a few lines play the sensor:

```bash
python3 - <<'END'
import sys
sys.path.insert(0, 'tools')
from chameleon import asm, model, sim

prog = asm.assemble_file('programs/hx711/hx711.cham')[0]
m = model.Model()
m.load_program(1, prog, start=True, div=0x780, in_base=1, in_right=0)   # engine 1
dout = [0] + [int(b) for b in f'{0x5A3C01:024b}'] + [1]    # ready, 24 bits, high
last = 0

def sensor(m):                      # called before every clock
    global last
    sck = m.pad_out(1)[0] & 1       # engine 1, output pin 0
    if sck and not last:
        dout.pop(0)
    last = sck
    m.pad_in[1] = dout[0] << 1      # engine 1, input pin 1

trace = sim.run(m, 3300, engines=(1,), on_clock=sensor)
print(''.join('#' if v else '_' for v in trace.pin(1, 0)[::30]))    # SCK, one character per tick
print(hex(m.host_pop(1)))
END
```

It prints 25 pulses and `0x5a3c01`.

A program that only sends needs no script. This gives it words and writes a waveform for GTKWave:

```bash
(cd tools && python3 -m chameleon.sim ../programs/uart_tx/uart_tx.cham --clocks 2000 \
    --set div=0x400 --set pull_bits=8 --tx 0x55,0xA3 --vcd uart_tx.vcd)
```

The file is `tools/uart_tx.vcd`. To see such a program's pins as text, use the script above, with `m.host_push(engine, word)` before `sim.run`.

## 4. Test it at the chip's pins

The test loads the program over SPI, as a real host does, and sees only pins. It has two judges that share no code with the program: a sensor written from the datasheet, and sigrok's `spi` decoder on the two wires.

```bash
cat > test/test_hx711_chip.py <<'END'
"""HX711 read-out through the chip pins: SCK on uio[0], DOUT on uio[1]."""
import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

PROGRAM = os.path.join(ROOT, 'programs', 'hx711', 'hx711.cham')
ENGINE = 1                          # engine 1 drives uio[7:0] after reset
DIV = round(0.5e-6 * 15e6 * 256)    # one tick is 0.5 us: 0x780
US = CLOCK_HZ / 1e6                 # clocks per us


async def start(dut, in_right):
    """Reset the chip, load the program, configure engine 1 and start it."""
    spi = await reset(dut)
    dut.uio_in.value = 1 << 1       # DOUT high: no result yet
    prog = asm.assemble_file(PROGRAM)[0]
    await spi.write(prog.base, prog.words)
    # After reset engine 1 reads ui_in. Its input 1 must read uio[1].
    await spi.write(host.xbar_in_addr(ENGINE),
                    [host.input_selects([None, host.in_pin_uio(1)])])
    await spi.write(host.engine_addr(ENGINE, host.CFG0),
                    host.cfg_words(prog.config(), DIV, in_base=1, in_right=in_right))
    await spi.write(host.engine_addr(ENGINE, host.CONTROL), [host.CTRL_START])
    return spi


async def sensor(dut, values, samples):
    """An HX711 written from its datasheet, not from the program. Records one
    sample per clock: SCK in bit 0, DOUT in bit 1."""
    async def clock():
        await FallingEdge(dut.clk)
        sck = int(dut.uio_out.value) & int(dut.uio_oe.value) & 1
        samples.append(sck | int(dut.uio_in.value) & 2)
        return sck

    async def dout(level, clocks):
        for _ in range(clocks):
            await clock()
        dut.uio_in.value = level << 1

    for value in values:
        await dout(0, round(20 * US))           # conversion done
        bits = [value >> (23 - k) & 1 for k in range(24)] + [1]
        for bit in bits:                        # the 25th pulse sets DOUT high
            while not await clock():
                pass
            await dout(bit, round(0.1 * US))    # at most 0.1 us after SCK rises
            while await clock():
                pass
    while True:
        await clock()


def check(samples, values, received):
    """The datasheet's timing, then sigrok on the wires, then the host's words."""
    sck = [s & 1 for s in samples]
    rises = [k for k in range(1, len(sck)) if sck[k] and not sck[k - 1]]
    falls = [k for k in range(1, len(sck)) if sck[k - 1] and not sck[k]]
    assert len(rises) == len(falls) == 25 * len(values), f'{len(rises)} clock pulses'
    assert all(0.2 <= (f - r) / US <= 50 for r, f in zip(rises, falls)), 'SCK high time'
    assert all((r - f) / US >= 0.2 for f, r in zip(falls, rises[1:])), 'SCK low time'
    for n, value in enumerate(values):
        first, last = rises[25 * n], rises[25 * n + 24]
        frame = samples[first - round(5 * US):last - 1]     # without the 25th pulse
        out = oracle.decode('spi', frame, CLOCK_HZ, {'clk': 0, 'miso': 1},
                            {'cpol': 0, 'cpha': 1, 'wordsize': 24})
        words = [data[2] for _, _, data in out if data[0] == 'DATA']
        assert words == [value], f'sigrok reads {words}, the sensor sent {value}'
    assert received == values, f'the host got {received}, the sensor sent {values}'


async def run(dut, values, in_right=False):
    """Three results and a slow host: the RX FIFO holds two, the third waits."""
    samples = []
    spi = await start(dut, in_right)
    cocotb.start_soon(sensor(dut, values, samples))
    await ClockCycles(dut.clk, round(len(values) * 80 * US))
    received = []
    for _ in values:
        status = (await spi.read(host.engine_addr(ENGINE, host.FIFO_STATUS)))[0]
        if status >> 2 & 3:                     # words in the RX FIFO
            received += await spi.read(host.engine_addr(ENGINE, host.RX_FIFO))
    check(samples, values, received)


@cocotb.test(skip=oracle is None, timeout_time=5, timeout_unit='ms')
async def chip_hx711(dut):
    await run(dut, [0x800001, 0x7FFFFE, random.getrandbits(24)])


@cocotb.test(skip=oracle is None, timeout_time=5, timeout_unit='ms')
async def chip_hx711_negative(dut):
    """The check must notice a wrong setting: the bits shifted in backwards."""
    try:
        await run(dut, [0x800001, 0x7FFFFE, 0x5A3C01], in_right=True)
    except AssertionError as error:
        dut._log.info('the check failed, as it should: %s', error)
    else:
        raise RuntimeError('the check passed a wrong setting')
END
sed -i 's/^COCOTB_TEST_MODULES = /&test_hx711_chip,/' test/Makefile
python3 scripts/check_jobs.py --no-ocaml --only hx711
```

The `sed` line adds the test to the list in `test/Makefile`. The last line must say `1 of 1 jobs passed: 2 chip tests`. The log is `.check/chip_test_hx711_chip.log`.

The test's random value changes with the seed. Try some:

```bash
COCOTB_RANDOM_SEED=2 python3 scripts/check_jobs.py --no-ocaml --only hx711
```

## 5. Make it fail once

A test that cannot fail checks nothing. `chip_hx711_negative` shows it for one fault. Try one by hand too, 23 bits in place of 24:

```bash
sed -i 's/set x, 23/set x, 22/' programs/hx711/hx711.cham
python3 scripts/check_jobs.py --no-ocaml --only hx711      # FAIL: 24 clock pulses
sed -i 's/set x, 22/set x, 23/' programs/hx711/hx711.cham
```

`timeout_time` in the test matters here. With a broken program an edge may never come, and without a limit the run never ends. The limit is chip time: 1 ms takes 15 to 30 seconds to simulate.

To see a failure as a waveform, run the module with `make` and open `test/tb.fst` in GTKWave (`sudo apt install gtkwave`):

```bash
(cd test && make COCOTB_TEST_MODULES=test_hx711_chip)
```

## 6. Finish

Write `programs/hx711/README.md`. It says which pins and settings the program needs, what the host words are, what was tested, and what the program does not do. Name the document you worked from. [programs/ps2](../programs/ps2/README.md) is an example.

```bash
cat > programs/hx711/README.md <<'END'
# hx711

Reads an HX711 load cell converter, channel A, gain 128.

- **Pins:** engine pin 0 is SCK, engine pin 1 is DOUT. The test uses engine 1 on `uio[1:0]`.
- **Settings:** `DIV` 0x780, `IN_BASE` 1, `IN_RIGHT` 0.
- **Host words:** one RX word per result, two's complement in bits 23:0. No TX words.
- **Tested in simulation:** `test/test_hx711_chip.py`, with a sensor model and sigrok's `spi` decoder.
- **Limits:** no channel B, no power-down.
END
python3 scripts/evidence.py          # writes a generated page again, and so does the next
python3 scripts/lane_matrix.py
python3 scripts/check_jobs.py --no-ocaml --only 'hx711|^(lint|evidence|blind|pytest)$'
```

The last command must say `5 of 5 jobs passed`. It takes 1 to 8 minutes, most of them in `pytest`, and more than 20 on a busy machine. It covers all that a new program and its test can break. The script starts one job per core. `--jobs 2` limits that. Run one `check_jobs.py` at a time: each run deletes the logs of the one before in `.check/`.

The full check also runs the tests of every other protocol. That is more than four hours of processor time, so well over an hour on four cores:

```bash
CHAMELEON_NO_OCAML=1 bash scripts/check.sh
```

Without `CHAMELEON_NO_OCAML=1` it also needs OCaml and SymbiYosys, to compare the Verilog with its source and to run the proofs. You need that only for a change in `hw/`.

To remove the example (before you add your own test, because this also resets the list in `test/Makefile`):

```bash
rm -r programs/hx711 test/test_hx711_chip.py
git checkout test/Makefile docs/evidence.md docs/lane-matrix.md docs/images/lane-matrix.svg
```

## Your own protocol

Copy the template and rename its parts. It has a small sender, a recorder for `uo_out` and a sigrok call:

```bash
name=myproto                         # letters, digits and _
mkdir programs/$name
cp programs/_template/protocol.cham programs/$name/$name.cham
cp programs/_template/test_protocol_chip.py test/test_${name}_chip.py
sed -i "s/^COCOTB_TEST_MODULES = /&test_${name}_chip,/" test/Makefile
```

Then, in the test:

- set `PROGRAM` to your file;
- replace `skip=True` with `skip=oracle is None`, or drop it if you do not use sigrok, and add the time limit of the example;
- rename the tests. Their names must start with `chip_`;
- write the checks and the negative test. Choose a fault that still lets the frame end, or the test waits until its time limit. As copied, the first test passes without checking a value, and the negative one fails until you write it;
- run it, make it fail once and finish as in steps 4 to 6, with your name in place of `hx711`.

The template's README is about a list of protocols that was sealed before the chip was final. Ignore its steps and write your own README.

### Pins

| | After reset | To change it |
|---|---|---|
| Engine 0 pins 0 to 5 | drive `uo_out[5:0]` | `spi.write(host.xbar_out_addr(n), [host.route(host.src_engine(engine, pin))])` |
| Engine 1 pins 0 to 7 | drive `uio[7:0]`, each with its own output enable | `spi.write(host.xbar_bidir_addr(n), [host.route(src, oe_src)])`, both from `host.src_engine(engine, pin)` |
| Inputs 0 to 7 of every engine | 0 to 4 read `ui_in[4:0]`, 5 to 7 read `uio[2:0]` | `spi.write(host.xbar_in_addr(engine), [host.input_selects([...])])` with `host.in_pin_ui(n)` or `host.in_pin_uio(n)` for each input |

- **Engine 1 drives `uio[0]` with its pin 0, but its input 0 reads `ui_in[0]`.** To read a `uio` pin, set the input select. If you forget it, the program waits for ever or reads 0, and there is no error.
- `uio` pins need `set pindirs`. `uo_out` pins always drive. They are 0 from reset until the program sets them, so a select that is active when low starts active. Set it in the first instruction.
- For an open-drain wire, keep the pin at 0 and switch its direction: `set pindirs` or `out pindirs`, where a 1 pulls the wire low. So invert the data before you send it with `out pindirs`: `mov osr, ~osr`. The test must then build the wire: low if either side pulls, else high. The function `bus()` in [test_ps2_chip.py](../test/test_ps2_chip.py) does this. The device model must let go of the wire after its last bit, or no stop can follow.
- The template's `record` sees only `uo_out`. For a bus on `uio`, start from `bus()` in the same test. That function gives the wire to the chip through `ui_in`. On `uio`, write it to `dut.uio_in`, and let the device that answers pull the wire low in the same loop.
- On the model, `m.pad_out(engine)` returns the values and the output enables of the 8 pins. For an open-drain wire you need the second one.
- In a test, drive `ui_in[4:0]` with `spi._pin(n, level)`. The other three `ui_in` pins are the host's SPI, so do not write `dut.ui_in`. `dut.uio_in` is free.

### Settings

`host.cfg_words(prog.config(), div, ...)` takes them by name. The model takes the same names in `load_program` and `--set`.

| Setting | Default | Meaning |
|---|---|---|
| `div` | none | `round(tick in seconds * 15e6 * 256)`. The shortest tick is 1/15 us, `0x100`. Count the ticks of one bit in your program, then divide the bit time by that |
| `out_right` | `True` | `True` sends bit 0 first. `False` sends the highest bit first |
| `in_right` | `True` | `True` is for the lowest bit first. The bits enter at bit 31, so 8 bits end in bits 31:24 of the RX word, and 9 bits are `word >> 23`. `False` is for the highest bit first, and the bits end in the low bits |
| `pull_bits`, `push_bits` | 32 | 8, 16 or 32. With `out_right=False`, set `pull_bits` to the size of your TX word, or its high bits are taken as data |
| `autopull`, `autopush` | `False` | `out` pulls and `in` pushes by itself at the word size |
| `side_base`, `out_base`, `in_base` | 0 | The first engine pin of `side`, `out pins` and `in pins`. Bit 0 of the value is that pin. `set pins`, `wait pin` and `jmp pin` count from pin 0 |

### Waiting, and who may be late

- A wait can give up: `mov tmo, x` sets the number of ticks, a `wait` with a timeout sets T, and `jmp t` goes on from there ([isa.md](isa.md), section on `WAIT`).
- `out pins, 2` with `out_right=False` puts the first of the two bits on the higher pin.
- An input takes a few clocks to get to the engine. So `in pins` in the same instruction as a side-set edge takes the value from before this edge ([architecture.md](architecture.md), "Input path").
- `python3 formal/ontime/gate.py FILE.cham` lists every pin edge that can come late, and who can cause it. It ends with exit code 1 until you allow it. A program that waits for the host at rest is meant to do that.

### A slow protocol

A frame of 50 ms takes 12 to 25 minutes, at 15 to 30 seconds for each millisecond. Two ways help. Run the engine faster than in life, with a smaller `div` and all times of the partner divided by the same number, as [blind_bench.py](../test/blind_bench.py) does, and say so in the README. And run one frame at its real rate in Verilator, with [test/realrate/board.py](../test/realrate/board.py).

### Engine or lane

A lane is worth it when a protocol needs bit-level work at a high rate: CRC, bit stuffing, NRZI or Manchester, clock recovery or a sync pattern. Everything else is engine code. The HX711 is engine only. CAN is a lane job: the lane does CRC15 and stuffing after 5 identical bits from register settings ([programs/can](../programs/can)). [lane-matrix.md](lane-matrix.md) shows which program uses which lane feature. Start from one that is close to yours.

### The judge

The judge must not share code with the program. Use a sigrok decoder where one exists, and a model of the other device written from the protocol's document. This lists the decoders:

```bash
python3 -c "from importlib.metadata import entry_points as e; print(*sorted(x.name for x in e(group='pysigrok.decoders')))"
```

- The channel and option names are in the decoder's source: `python3 -c "import decoders.spi.pd as d; print(d.__file__)"`.
- `oracle.decode` returns `(start, end, data)` tuples. Some decoders, such as `ps2` and `pwm`, give annotations only. Then the list is empty and there is no error: pass `annotations=True`. Each `data` is then `[class, [text, ...]]`, and the class is the index in the decoder's `annotations`.
- Always check that the result is not empty, and compare values.
- Record some idle time before and after the traffic. Many decoders need it.
- A decoder for a similar bus can serve. sigrok's `i2c` reads any bus with a start, 8 bits, an acknowledge and a stop. It splits the first byte into a 7-bit address and a direction, so put that byte together again: `address * 2 + read`. If yours sends the lowest bit first, then reverse the bits of each byte.
- With no decoder for your protocol, decode the recorded pin in the test, from the document's timing. [test_ws2812_chip.py](../test/test_ws2812_chip.py) does this.

### Around the frame

Test what happens around a frame too. The PS/2 program passed its first test and still broke two timing rules. Many of the [85 faults](firmware-verification.md) that later checks found in this library were outside the frame:

- two frames queued together: is the gap between them long enough;
- a frame of several words: how does the program know the last one? A spare bit of the TX word can say so;
- a slow host: does the program stall where the bus may rest;
- the start after an error, a retry, or the other side letting go of the bus;
- a frame that breaks off in the middle: does the next one still arrive. One SPI write of one word takes about 700 clocks (12 us), so a fast frame is over before the next write lands. Raise `div` in that test, and wait for an edge on the pin first;
- two values that are equal in the easy case, such as the two sender addresses of an ARP request: which one does the standard ask for;
- more than one random seed.

### When it does not work

- **No edge on the pin:** read `await spi.read(host.engine_addr(ENGINE, host.DEBUG0), 6)`. The words are PC, X, Y, OSR, ISR and status. The PC is the address of the instruction that waits. `status & 7` is 0 stopped, 1 running, 2 halted, 3 illegal instruction, 4 stack fault.
- **The RX word is 0:** an empty RX FIFO also reads 0. Look at `FIFO_STATUS` first, as the example does. Its bits 3:2 are the number of words in the RX FIFO.
- **Words are missing on the way out:** a write to a full TX FIFO is dropped. It holds 2 words, and bits 1:0 of `FIFO_STATUS` are how many are in it.
- **`SimTimeoutError`:** the test waited for an edge that never came, or the limit is too short for your frame. The message does not say which. Raise the limit once. If it is still there, look for the edge.
- **Words are missing on the way in:** if the host does not read in time, a program with `push noblock` loses them. Bits 11:8 of `IRQ_STATUS` say so, one for each engine ([host-interface.md](host-interface.md)).
- **One test of a module:** put `COCOTB_TEST_FILTER=chip_hx711` in front of the `make` line of step 5.
- **All bits are there, in the wrong order:** see `out_right`, `in_right` and the word size above.
- **A check says that a page is stale:** run the two scripts of step 6 again.

## Where the limits are

- An engine issues at most one instruction every 4 clocks (15 M per second at 60 MHz), and most bit loops take two instructions per bit. Lanes work on every clock.
- The FIFOs hold 2 words each way, so a host must keep up with fast streams.
- Programs share 1024 words of memory.
- There are 4 engines and 2 lanes, shared by every protocol running at once.
