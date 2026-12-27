# Real Driver Bugs, Found on the Wire

RESULT_LINES

Everything here is simulation: the chip, the microcontroller, and the devices on the bus.

```bash
bash demos/real-bugs/run.sh             # all of them, judged
bash demos/real-bugs/run.sh pcf8563     # one, by name
```

`run.sh` names what it needs, and fetches the drivers at fixed commits. One bug takes about 3 minutes, three run at once.

## Why

The main demo, [from a byte on a wire to a line of C](../wire-to-code/README.md), debugs a program that we wrote, with a bug that we put in. These bugs were made by other people, in drivers that others wrote, and others repaired them. The repair says which code was wrong. So the answer key is not ours either.

Zephyr is an operating system for microcontrollers. Its history is public. Each driver here is **the file as it was one commit before its fix**, unchanged.

**The list came first.** The rule, the 20 bugs, the wrong byte, the right byte and the scoring were [written down](list.md) and pushed as the branch [`real-bugs-first`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/real-bugs-first) before any of the drivers was run. The rule takes the fixes newest first. No bug was swapped afterwards.

## What Happens in a Run

1. A small program calls the driver through its public interface, the way the commit message describes. It runs on a RISC-V microcontroller, and Zephyr's own I2C driver makes the bus.
2. Chameleon sits in the middle of the I2C bus and on the JTAG port of the processor. GDB gets one breakpoint, from the list and not from the fix: *stop when this register gets a byte other than the right one*.
3. The chip holds the clock line at that byte, and halts the processor. `backtrace` shows who is sending it.
4. [`score.py`](score.py) compares the innermost line of the driver with the lines that the fix changed. Nobody types a result.
5. sigrok reads the recorded wires, and has to find the same byte at the same place.
6. **The control:** the same program and the same breakpoint, with the driver after the fix. GDB must not stop, and sigrok must read the right byte.

## The Result

**Line**: the fix changes the very statement. **Function**: another line of the same function. **Definition**: a macro or a table that the statement uses. **Elsewhere**: something else, which is a miss. Line numbers are those of the file before the fix.

<!-- table zephyr: judge.py --write -->

<!-- end of table -->

## A Second Project

Does it only work on Zephyr? The same rule, applied to [RIOT](https://github.com/RIOT-OS/RIOT), another operating system for microcontrollers, finds two bugs. [Their list](riot.md) was also pushed before they ran. The drivers are RIOT's, unchanged. The bus below them is still made by Zephyr's I2C driver.

<!-- table riot: judge.py --write -->

<!-- end of table -->

## The Misses

MISSES

## Going Back in Time

BACK

## What a Person Sees Further Up

VARIABLES

## How It Is Checked

[`judge.py`](judge.py) prints seven checks for each bug, and a bug has a score only if all seven pass. The [workflow](../../.github/workflows/real-bugs.yaml) runs the whole list on seven machines. It fails if a run says anything else than [`results.json`](results.json) and the table above.

[`plant.py`](plant.py) puts faults in, and the checks have to notice each one: another wrong byte in the list, another right byte, another register, a GDB that reports another byte than the wires, and a recording that is cut off. One more fault gets a simulation of its own: a list with the right and the wrong byte swapped. Then GDB runs past the bug, stops in the repaired driver, and the judge fails.

```bash
python3 demos/real-bugs/plant.py pcf8563          # after run.sh, on its recordings
python3 demos/real-bugs/plant.py --run pcf8563
```

## What Is Ours, and What Is Not

| Part | From |
|---|---|
| The drivers, before and after the fix | Zephyr, unchanged. [`files.lock`](files.lock) has the commit and the SHA-256 of each file |
| The I2C driver below them and the headers | Zephyr at `475e3623`: `i2c_bitbang.c`, `i2c.h`, `sensor.h`, `gpio.h` and what they include, unchanged |
| The processor | [Hazard3](https://github.com/Wren6991/Hazard3), an open RISC-V core |
| GDB, OpenOCD, sigrok | Unchanged. sigrok's I2C decoder reads the wires |
| The kernel | **Ours**: [`shim/`](shim), a stand-in. One thread, semaphores and locks that never wait, work that runs at once, sleeps that are 1,000 times shorter. No interrupts and no RTIO |
| The devicetree and Kconfig settings | **Ours**: one small header for each bug in [`cases/`](cases) |
| The programs | **Ours**: one or two calls of the public interface each, in [`cases/`](cases) |
| The devices | **Ours**: [`devices.h`](devices.h). Registers that hold what is written, with an ID and a "ready" bit where the driver asks for one |
| The board, the server for GDB, the chip's two programs | Those of [wire-to-code](../wire-to-code/README.md) and [wrong-bytes](../wrong-bytes/README.md), not changed for this |

Zephyr is under the Apache License 2.0, copyright of its authors. [The list](list.md) names the author of each fix. The files in [`web/`](web) hold short excerpts for the website, with the same license.

## What This Does Not Show

- **Finding an unknown bug.** All of these were known. The breakpoint needs somebody who knows which byte is wrong, from a data sheet or a logic analyzer. The tool goes from the byte to the code, and not from the symptom to the byte.
- **All of Zephyr's bugs.** The rule asks for a wrong byte on an I2C bus with register addresses of one byte. Bugs in readings, locks, interrupts and power are out.
- **Real hardware.** There is no chip and no board yet. The devices are tables, and the kernel is a stand-in. A bug that needs two threads would not show.
- **A bus made by hardware.** The processor makes the bus with its own instructions here. With an I2C block, interrupts or DMA the processor has moved on when the byte is on the wire ([limitations](../../docs/limitations.md)).
- **A judge without a judgement.** A script applies the first two points of the rule. Whether a wrong byte goes over the bus was decided by reading, by an AI, before the runs.
