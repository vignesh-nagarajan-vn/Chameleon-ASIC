# From a Byte on a Wire to a Line of C

A value on a bus is wrong. A logic analyzer shows the byte. A debugger shows the program. Neither says which line of the program made that byte.

Here one Chameleon sits on both: in the middle of the I2C bus, and on the JTAG port of the processor that drives it. When a byte hits a breakpoint, the chip holds the clock line low. The program cannot get past the loop that waits for this line. So however long it takes to halt the processor over JTAG, it is still inside the call that moves this byte, and `backtrace` names it. [Explainer 22](../../docs/explainers/22-from-the-wire-to-the-code.md) tells it without code.

```bash
bash demos/wire-to-code/run.sh          # four scenes, judged
bash demos/wire-to-code/run.sh play     # a GDB prompt of your own
```

![The held clock, and the two call stacks behind the byte](../../docs/images/wire-to-code.svg)

## The Bug

[thermostat.c](fw/thermostat.c) runs on a small RISC-V microcontroller. It stores a limit of 80 degrees in an EEPROM, logs a few readings of a sensor in the same EEPROM, and then keeps the alarm at the limit. After a while the limit is 21.

The wrong value never was in the memory of the processor before it came in over the bus. So a watchpoint in the processor cannot catch the moment it went wrong. The moment is on the wire.

## What GDB Shows

The registers of the devices on the bus are memory for GDB, from `0xc0000000` up: `0xc0500020` is register 0x20 of the EEPROM at device address 0x50. GDB loads the program through the chip and waits for a limit that is not 80:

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

## Who Made What

| Part | From |
|---|---|
| GDB, OpenOCD, GCC | Unchanged, as Ubuntu ships them |
| The processor | [Hazard3](https://github.com/Wren6991/Hazard3) with its own debug module, at a fixed commit. The 16 KiB RAM and the two pins around it are ours |
| The chip | The frozen RTL. Engine 0 runs `programs/jtag` (3 words), engine 1 `programs/i2c_break` (230 words). Neither program is new |
| `thermostat.c`, the sensor, the EEPROM | Ours |
| [debugger.py](debugger.py) | Ours, on the host. It gives GDB one target made of two: bus addresses go to the server of [demos/breakpoints](../breakpoints/README.md), everything else to OpenOCD |

## How It Is Judged

[judge.py](judge.py) finds the two lines in the C source by their text, and lets sigrok decode both sides of the recorded bus.

| Scene | What has to happen |
|---|---|
| `session` | The run above. sigrok has to find the same byte at the same place, and the same bytes on both sides of the chip |
| `live` | GDB changes the wrong 21 to 80 on the wire. sigrok sees 21 on one side and 80 on the other. The processor then stops at a normal breakpoint, and its variable is 80 |
| `fixed` | A control: the repaired program. The watchpoint must not stop it, and the limit stays 80 |
| `letgo` | A control: the same halt, but the chip lets the byte go first. The call stack then shows a later transfer. So it is the held wire that makes the answer right |

On 2026-12-25 all 16 checks passed. A recorded byte held the bus for 42 ms of chip time, most of it for reading the registers and the stack over JTAG. A byte itself takes 0.1 ms. The four scenes took 96 s side by side on GitHub's machine ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51826927619)) and 3 minutes on a laptop.

## Limits

- Simulation of the chip's RTL on ideal wires. There is no chip yet.
- It works because this program drives the two pins itself and waits for the clock line. A processor with an I2C block, an interrupt or DMA has moved on by the time the byte is on the wire. There the call stack shows what runs meanwhile.
- The halt is slow. While it lasts, the rest of the program does not run and the bus waits. A program with a deadline would miss it.
- GDB can watch three bus addresses at a time.
- `reverse-stepi` also stops at bytes that the program read. They are not recorded with `record writes`, so GDB has only the address on the wire there. `record all` keeps them too, and is slower.
- Memory of the past is what was recorded: `.data`, `.bss` and the stack in use. GDB gets an error for anything else, not today's value.
- After a stop on the bus, `continue` lets the byte go. `stepi` does too, and then moves the processor by one instruction.

Debuggers and logic analyzers that trigger each other are old. We know of none that keeps the software inside the call that belongs to the byte, by holding the bus. That is from a search of public pages, so it is not proof.
