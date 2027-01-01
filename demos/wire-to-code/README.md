# From Byte to Code: From a Byte on a Wire to a Line of C

A value on a bus is wrong. Today the wire and the code are two worlds. A logic analyzer shows the byte, but not who sent it. A debugger shows the program, but not the wire. In between, a person guesses, adds a print, and tries again.

![Today: 21 is on the wire, and a person guesses at the code. With Chameleon: the wire is held, and GDB goes back to thermostat.c, line 30](../../docs/images/byte-to-code.svg)

**With Chameleon the question changes from "what is on the wire?" to "which line put it there?"** The chip sits on both: in the middle of the I2C bus, and on the JTAG port of the processor that drives it. When a byte hits a breakpoint, the chip holds the clock line low. The program cannot get past the loop that waits for this line. So however long it takes to halt the processor over JTAG, it is still inside the call that moves this byte, and `backtrace` names it. [Explainer 22](../../docs/explainers/22-from-the-wire-to-the-code.md) tells it without code.

```bash
bash demos/wire-to-code/run.sh          # all scenes, judged
bash demos/wire-to-code/run.sh zephyr   # one: the bug behind Zephyr's I2C driver
bash demos/wire-to-code/run.sh play     # a GDB prompt of your own
```

The same works on a real wire: with the chip on an FPGA board, GDB finds the process of Linux and the line of C behind a byte ([fpga/acorn](../../fpga/acorn/README.md#a-thermostat-on-a-real-wire)). Seven of the nine scenes of this page also ran on a board, with the chip, the microcontroller and models of the devices in one FPGA ([fpga/debugger](../../fpga/debugger/README.md)). What follows is from the simulation.

**Why a protocol emulator can do this.** Only something that speaks the protocol can hold a conversation politely, in the middle of a byte. The chip has no breakpoint hardware. The debugger is a program like any other, nearly all of it written after the hardware was frozen.

**Who does what.** The chip does what must happen in time: it holds the wire in the middle of a byte. The processor is stuck then, so its halt can wait. The host asks for it, and the chip carries the JTAG signals. The host also keeps the history and talks to GDB. That is a choice, and it is why the debugger needs no hardware of its own.

There are two programs here. In the first one, the I2C driver is ours. In [the second one](#on-a-driver-we-did-not-write) it is Zephyr's, unchanged.

![The held clock, and the two call stacks behind the byte](../../docs/images/wire-to-code.svg)

## The Bug

[thermostat.c](fw/thermostat.c) runs on a small RISC-V microcontroller. It stores a limit of 80 degrees in an EEPROM, logs a few readings of a sensor in the same EEPROM, and then keeps the alarm at the limit. After a while the limit is 21.

The bug is ours. [demos/real-bugs](../real-bugs/README.md) does the same with 20 bugs that Zephyr had already fixed, and scores the call stack against each fix.

The wrong value never was in the memory of the processor before it came in over the bus. So a watchpoint in the processor cannot catch the moment it went wrong. The moment is on the wire.

## What GDB Shows

The registers of the devices on the bus are memory for GDB, from `0xc0000000` up: `0xc0500020` is register 0x20 of the EEPROM at device address 0x50. GDB loads the program through the chip and waits for a limit that is not 80. With `run.sh play` you can type the same. It has already typed `load` and `monitor record writes`, which the step back in time needs:

```text
(gdb) rwatch *(unsigned char *) 0xc0500020 if *(unsigned char *) 0xc0500020 != 80
Hardware read watchpoint 1: *(unsigned char *) 0xc0500020

(gdb) continue
Hardware read watchpoint 1: *(unsigned char *) 0xc0500020
Value = 21 '\025'
wait_for_clock () at i2c.c:28
28	    while (!(PINS & SCL))                           /* a device may hold it low */

(gdb) backtrace
#0  wait_for_clock () at i2c.c:28
#1  0x00000116 in clock_bit (bit=bit@entry=1) at i2c.c:37
#2  0x00000174 in receive () at i2c.c:76
#3  0x00000272 in i2c_read_register (device=device@entry=80 'P', reg=reg@entry=32 ' ') at i2c.c:107
#4  0x00000060 in update_alarm () at thermostat.c:37
#5  0x000000a2 in main () at thermostat.c:48

(gdb) delete
(gdb) watch *(unsigned char *) 0xc0500020
Hardware watchpoint 2: *(unsigned char *) 0xc0500020
(gdb) reverse-continue
The bus stays held. This is the past: it can be read, not changed.
Hardware watchpoint 2: *(unsigned char *) 0xc0500020
Old value = 21 '\025'
New value = 80 'P'
wait_for_clock () at i2c.c:28
28	    while (!(PINS & SCL))                           /* a device may hold it low */

(gdb) monitor here
in the past, byte 7 of 9: write 0x500020, 21

(gdb) backtrace
#0  wait_for_clock () at i2c.c:28
#1  0x00000116 in clock_bit (bit=bit@entry=1) at i2c.c:37
#2  0x00000158 in send (value=value@entry=21 '\025') at i2c.c:69
#3  0x00000236 in i2c_write_register (device=device@entry=80 'P', reg=32 ' ', value=21 '\025') at i2c.c:95
#4  0x00000042 in log_reading (degrees=<optimized out>) at thermostat.c:30
#5  0x00000098 in main () at thermostat.c:46

(gdb) frame function log_reading
#4  0x00000042 in log_reading (degrees=<optimized out>) at thermostat.c:30
30	        i2c_write_register(EEPROM, LOG + entries, degrees);
(gdb) print entries
$1 = 2 '\002'

(gdb) frame function i2c_write_register
#3  0x00000236 in i2c_write_register (device=device@entry=80 'P', reg=32 ' ', value=21 '\025') at i2c.c:95
95	    send(value);
(gdb) print value
$2 = 21 '\025'
```

The first stop is a byte on the wire that waits. The second is in the past: `reverse-continue` goes back to the byte that overwrote the limit, and `backtrace` shows the processor as it was then. It is the third log entry, and there is room for two. (`degrees` is optimized out in that frame, so the script reads the value one frame further in.)

`monitor record writes` makes this possible. The chip then stops at every byte that the program writes to a device, just long enough to read the registers, the variables and the stack over JTAG.

## On a Driver We Did Not Write

A driver written for a demo could be written to wait in the right place. So the same question goes to [`drivers/i2c/i2c_bitbang.c`](https://github.com/zephyrproject-rtos/zephyr/blob/4e66dbffab0d56bca34990519c5d1cdcc98dcf36/drivers/i2c/i2c_bitbang.c) of the [Zephyr](https://github.com/zephyrproject-rtos/zephyr) operating system, release 4.5.1. `build.sh` fetches it at a fixed commit and stops if a file differs from that commit. The program makes its calls through Zephyr's own `<zephyr/drivers/i2c.h>`.

[zephyr/thermostat.c](zephyr/thermostat.c) keeps a limit of 80 at address 0x18 of the EEPROM and saves a reading of 4 bytes at 0x1D. After the first reading the limit is 21. No line of the program writes to 0x18 again.

```text
(gdb) rwatch *(unsigned char *) 0xc0500018 if *(unsigned char *) 0xc0500018 != 80
(gdb) continue
Hardware read watchpoint 1: *(unsigned char *) 0xc0500018
Value = 21 '\025'

(gdb) delete
(gdb) watch *(unsigned char *) 0xc0500018
(gdb) reverse-continue
Hardware watchpoint 2: *(unsigned char *) 0xc0500018
Old value = 21 '\025'
New value = 80 'P'

(gdb) backtrace
#0  0x00000250 in i2c_set_scl (context=context@entry=0x5b8 <bitbang>, state=state@entry=1) at drivers/i2c/i2c_bitbang.c:86
#1  0x0000036e in i2c_read_bit (context=context@entry=0x5b8 <bitbang>) at drivers/i2c/i2c_bitbang.c:171
#2  0x000003b2 in i2c_write_byte (context=context@entry=0x5b8 <bitbang>, byte=21 '\025') at drivers/i2c/i2c_bitbang.c:190
#3  0x000004fe in i2c_bitbang_transfer (context=0x5b8 <bitbang>, msgs=0x3f94, num_msgs=1 '\001', target_address=80) at drivers/i2c/i2c_bitbang.c:263
#4  0x00000208 in transfer (dev=<optimized out>, msgs=<optimized out>, num_msgs=<optimized out>, addr=<optimized out>) at shim/board.c:31
#5  0x00000048 in z_impl_i2c_transfer (dev=<optimized out>, msgs=msgs@entry=0x3f88, num_msgs=num_msgs@entry=2 '\002', addr=addr@entry=80) at include/zephyr/drivers/i2c.h:1020
#6  0x0000009e in i2c_transfer (addr=80, num_msgs=2 '\002', msgs=0x3f88, dev=<optimized out>) at shim/zephyr/syscalls/i2c.h:11
#7  i2c_burst_write (dev=<optimized out>, dev_addr=dev_addr@entry=80, start_addr=<optimized out>, start_addr@entry=29 '\035', buf=buf@entry=0x3fbc "\031\t)\025o", num_bytes=num_bytes@entry=4) at include/zephyr/drivers/i2c.h:1760
#8  0x000000fa in save_reading (degrees=<optimized out>) at thermostat.c:30
#9  0x0000019e in main () at thermostat.c:48

(gdb) frame function save_reading
30		i2c_burst_write(bus, EEPROM, READING, reading, sizeof(reading));
(gdb) print/d reading
$1 = {25, 9, 41, 21}
```

A write of 4 bytes at 0x1D looks as if it ends at 0x20. But a 24C02 stores pages of 8 bytes, and a write stays in its page. After 0x1F comes 0x18, which is the limit. sigrok's EEPROM decoder says the same: `Page write crossed page boundary from page 3 to 4!`. The repaired program saves its readings at 0x20. (Zephyr also has an EEPROM driver, which splits such a write. This program does not use it.)

**What is ours here.** The program with its bug, the sensor, the EEPROM, and a small shim in place of the Zephyr kernel, in [zephyr/shim](zephyr/shim):

| File | Does |
|---|---|
| `board.c` | Sets and reads the two pins, and joins them to the I2C calls. In a full Zephyr build this is `i2c_gpio.c` with a GPIO driver |
| `zephyr/kernel.h` | The cycle counter, and a sleep that is a loop. There is no scheduler |
| `zephyr/device.h` | The device structure without the device tree |
| `zephyr/syscalls/`, `zephyr/rtio/` | What a Zephyr build generates or what is not used here |

**The wait.** The driver waits for a held clock only with `CONFIG_I2C_GPIO_CLOCK_STRETCHING`, which is on by default in Zephyr, and gives up after a timeout. The demo sets it to 2 s, and the longest stop was 419 ms. Zephyr's default of 100 ms also passed, with a stop of 434 ms (`STRETCH_US=100000`). The driver counts processor cycles, and this core stops its cycle counter while a debugger holds it. On a core whose counter runs on, set the timeout above the longest stop.

## Random Programs

Two bugs are two examples. So [lines/randomc.py](lines/randomc.py) makes C programs from a seed: functions with random call graphs, loops, conditions, tables, pointers, recursion and four kinds of I2C calls on three devices. The driver is Zephyr's again. For each program:

1. The computer builds the same text against [lines/host.h](lines/host.h) and runs it. There the C compiler itself says on which line each I2C call stands, and which lines called that function. This is the truth, and neither the chip nor GDB has a part in it.
2. The microcontroller runs it under GDB. GDB stops once at a random byte (`awatch`), goes back to another one (`reverse-continue`), and then visits every byte with `reverse-stepi`.
3. For each byte the direction, the address, the value, a counter in the program and the line of the call must be the true ones. sigrok must read the same bytes from the recorded wires.

**3358 of 3364 bytes traced to the right line**, in 100 programs: seeds 1 to 100, no run left out. A program with fewer than 20 or more than 60 bytes on the bus is drawn again before the chip sees it. The seed also picks one of the four optimization settings that Zephyr offers.

| Built with | Programs | Right line | Right call stack, all of it |
|---|---|---|---|
| `-O0` | 25 | 823 of 823 | 823 |
| `-Og` | 25 | 865 of 865 | 865 |
| `-Os` | 25 | 848 of 849 | 826 |
| `-O2` | 25 | 822 of 827 | 789 |
| All | 100 | **3358 of 3364** | **3303** |

199 of the 200 stops with `awatch` and `reverse-continue` were at the right byte and line. Every seed is in [lines/results.txt](lines/results.txt).

**The six wrong lines** are in seeds 10, 27 and 59, and they have one cause. The bus call is the last thing its function does. An optimizing compiler then jumps instead of calling, and the function has gone when the byte is on the wire. No register and no memory holds its line. GDB names the line that called the function, one level too high. This is a limit of debugging optimized code, on this chip and on any other.

**The 61 incomplete call stacks** are in 11 programs, and include those six. The rest have the right line but miss a function in between, or show one twice. `--plain` tells the compiler to keep every call. With it, these 11 programs give 335 of 335 lines and 335 of 335 call stacks.

```bash
python3 demos/wire-to-code/lines/lines.py --seeds 1-100            # 2.6 hours on 3 cores
python3 demos/wire-to-code/lines/lines.py --short                  # four small programs in 3 minutes, as in CI
```

**What it found before this count.** A first run with seeds 1 to 11 was stopped, because it showed two faults outside the chip. Both are fixed, and then the count began again at seed 1.

- No program built with `-O0` finished. The RAM of the simulated microcontroller gave the old value to a load right after a store to the same word. The demo now has [its own RAM](rtl/ahb_ram.v). All nine scenes say the same with the old and the new RAM.
- GDB named the wrong line for one byte of seed 11. GCC marks some line entries as "no statement", and GDB skips those. The build now has `-gno-statement-frontiers`. It changes the debug information and not one byte of the machine code. Use it for your own program too.

What the number does not cover: a byte means a data byte, because device addresses and register numbers are not stops. The programs never read without a register number right after a write that wrapped in its page (see Limits). The EEPROM model is ready at once after a write.

## Who Made What

| Part | From |
|---|---|
| GDB, OpenOCD, GCC | Unchanged, as Ubuntu ships them |
| The processor | [Hazard3](https://github.com/Wren6991/Hazard3) with its own debug module, at a fixed commit. The 16 KiB RAM and the two pins around it are ours |
| The chip | The frozen RTL. Engine 0 runs `programs/jtag` (3 words), engine 1 `programs/i2c_break` (230 words). Neither program is new |
| The I2C driver of the second program | [Zephyr](https://github.com/zephyrproject-rtos/zephyr) 4.5.1, unchanged and fetched at a fixed commit: `i2c_bitbang.c`, `i2c.h` and the headers they include. Copyright of its authors, Apache-2.0 |
| Both programs, the first one's `i2c.c`, the shim, the sensor, the EEPROM | Ours |
| [debugger.py](debugger.py) | Ours, on the host. It gives GDB one target made of two: bus addresses go to the server of [demos/breakpoints](../breakpoints/README.md), everything else to OpenOCD |

## How It Is Judged

[judge.py](judge.py) finds the two lines in the C source by their text, and lets sigrok decode both sides of the recorded bus.

| Scene | What has to happen |
|---|---|
| `session` | The run above. sigrok has to find the same byte at the same place, and the same bytes on both sides of the chip |
| `live` | GDB changes the wrong 21 to 80 on the wire. sigrok sees 21 on one side and 80 on the other. The processor then stops at a normal breakpoint, and its variable is 80 |
| `fixed` | A control: the repaired program. The watchpoint must not stop it, and the limit stays 80 |
| `letgo` | A control: the same halt, but the chip lets the byte go and holds the next one. The call stack then shows a later transfer. So it is the held wire that makes the answer right |
| `zephyr` | The second run above. Both call stacks have to go through Zephyr's functions and end at the right line of the program. sigrok has to find the same byte, and has to warn about the page |
| `zephyr-fixed` | A control: the repaired program. Four readings, no stop, no warning from sigrok |
| `zephyr-letgo` | The same control. The call stack shows the next transfer, and the call that sends 21 is gone |
| `export`, `export-fixed` | The recording behind the [website](https://vigneshnagarajan.me/Chameleon-ASIC/): GDB steps back to every byte of both programs. It has to name the right line for each, and the page has to show the same ([export.py](export.py)) |

On 2026-12-25 all 16 checks of the first four scenes passed. On 2026-12-26 all 38 checks of the nine scenes passed, in 167 s on 4 cores. A recorded byte held the bus for 42 ms of chip time, most of it for reading the registers and the stack over JTAG. A byte itself takes 0.1 ms. The four scenes took 96 s side by side on GitHub's machine ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51826927619)) and 3 minutes on a laptop.

## Limits

- The chip counts addresses up from the register pointer. That a write wraps in its page is a rule of the EEPROM, so the host adds it (tested in `tools/tests/test_page_wrap.py`): `PAGE` in [bench.py](bench.py) says 8 bytes for device 0x50. A read that sends no pointer after such a write gets the wrong address.
- Simulation of the chip's RTL on ideal wires, and [one run on an FPGA board](../../fpga/debugger/README.md), where the bus was inside the FPGA. There is no chip yet.
- It works because this program drives the two pins itself and waits for the clock line. A processor with an I2C block, an interrupt or DMA has moved on by the time the byte is on the wire. There the call stack shows what runs meanwhile, and [another demo](../i2c-block/README.md) looks for the thread that waits.
- The halt is slow. While it lasts, the rest of the program does not run and the bus waits. A program with a deadline would miss it.
- GDB can watch three bus addresses at a time.
- `reverse-stepi` also stops at bytes that the program read. They are not recorded with `record writes`, so GDB has only the address on the wire there. `record all` keeps them too, and is slower.
- Memory of the past is what was recorded: `.data`, `.bss` and the stack in use. GDB gets an error for anything else, not today's value.
- After a stop on the bus, `continue` lets the byte go. `stepi` does too, and then moves the processor by one instruction.

Debuggers and logic analyzers that trigger each other are old. We know of none that keeps the software inside the call that belongs to the byte, by holding the bus. That is from a search of public pages, so it is not proof.
