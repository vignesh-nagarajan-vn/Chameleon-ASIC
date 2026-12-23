# Breakpoints on a live bus

GDB stops programs. Here it stops a bus.

Chameleon sits on the wires between a Linux machine and two I2C devices, a
temperature sensor and an EEPROM. A stock GDB sets a watchpoint on a sensor
register. When Linux reads that register, the bus stops in the middle of the
transfer. GDB shows the byte on the wire, changes it, and lets the bus go on.
Linux reads 91 degrees from a sensor that says 21.

The stop is legal. An I2C device may hold the clock line low when it needs
time, and the chip does that to Linux while it holds the sensor in the same
way. Neither side is changed and neither sees an error.

```
Linux guest in QEMU                                 stock GDB
  lm75 and at24 drivers                                 | remote protocol
        | virtio I2C                                    v
        v                                           gdbstub.py
  harness.cpp: bus controller                           | host SPI
        |                                               v
        +--- upstream SCL, SDA ---> Chameleon (RTL, programs/i2c_break)
                                        |
                                        +--- downstream SCL, SDA ---> LM75, 24C02
```

Run it:

```bash
bash demos/breakpoints/run.sh
```

It needs QEMU, GDB, BusyBox, zstd, cpio, Verilator, a C++ compiler and Python 3
with `test/requirements.txt`. No root. It ends with `run.sh: PASS` or `FAIL`.

## A run

On 2026-12-22, shortened. The left side of the story, from GDB:

```text
(gdb) rwatch *(unsigned char *) 0x480000
Hardware read watchpoint 1: *(unsigned char *) 0x480000
(gdb) continue
Hardware read watchpoint 1: *(unsigned char *) 0x480000
Value = 21 '\025'
(gdb) set var *(unsigned char *) 0x480000 = 91
(gdb) stepi
0x00480001 in ?? ()
(gdb) watch *(unsigned char *) 0x500005
(gdb) continue
Hardware watchpoint 2: *(unsigned char *) 0x500005
New value = 50 '2'
(gdb) set var *(unsigned char *) 0x500005 = '9'
(gdb) detach
```

And from Linux, which was told nothing:

```text
linux: temp1_input = 21000
linux: temp1_input = 91000
linux: temp1_input = 21000
linux: wrote 'temp=21' to the EEPROM
linux: the EEPROM says 'temp=91'
linux: errors in dmesg: 0
```

![The edited read on both sides of the chip: the sensor sends 21, the bus stands still for 3.5 ms, and Linux receives 91](../../docs/images/breakpoint.svg)

## GDB's view of a bus

| In GDB | On the wire |
|---|---|
| Address `0xDDRRII` | Device `DD`, register `RR`, byte `II` after the register pointer |
| Address `0xDD00RR` | The same for a device that counts its pointer up, such as the EEPROM (`LINEAR` in `bench.py`) |
| `rwatch`, `watch`, `awatch` | Stop when that byte is read, written, or either |
| `print`, `x` | The byte in flight. Elsewhere, the last byte seen at that address |
| `set var` | Change the byte in flight. Other addresses are refused |
| `stepi` | Let one byte pass |
| `continue`, Ctrl-C, `detach` | Run, stop at the next byte, leave the bus alone |
| `$pc` | The address of the byte in flight |
| `monitor trace` | The last 16 bytes |

GDB conditions work too, because GDB evaluates them itself:
`condition 1 *(unsigned char *) 0x480000 > 30`. The chip compares every byte
against the watchpoints by itself, so the bus is not slowed by the host until
one matches. Three watchpoints fit (an `awatch` takes two). The fourth slot is
for halting and stepping.

## Nothing of ours on the bus

In the run above, the bus controller, the sensor and the EEPROM are our own
models. In this one they are not:

```bash
SCENE=monitor bash demos/breakpoints/run.sh
```

| Part | Whose code |
|---|---|
| Controller | Linux. `parport_pc` finds a PCI card with a parallel port, and `i2c-parport` makes every edge of SCL and SDA through the port's data register |
| Device | QEMU. A second, paused QEMU has a graphics card (`ati-vga`) with a monitor on its I2C lines, and QEMU's own code answers there |
| Judge | sigrok's `edid` decoder on both sides, and the checksum in the data |

A monitor describes itself in 128 bytes. The last one makes the sum 0. While
Linux reads them, GDB replaces the name, one letter per stop, and then corrects
the checksum:

```text
(gdb) rwatch *(unsigned char *) 0x500071
(gdb) continue
Value = 81 'Q'
0x500071: Q -> G
0x500072: E -> D
0x500073: M -> B
...
(gdb) the checksum: 59 -> 127

linux: the monitor is 'QEMU Monitor'
linux: the monitor is 'GDB was here'
linux: the monitor is 'QEMU Monitor'
```

What is ours here is the wire: [parport.py](parport.py) presents the card's
registers to QEMU and moves two bits, and `Monitor` in `harness.cpp` moves two
bits to and from the graphics card. It needs QEMU 10.1 or newer.

**How long may a stop last?** This driver waits one second for a held clock.
`SCENE=patience` holds a read for 2.5 seconds. Linux gives it up and asks again,
so the change is lost. Mostly it gets the sensor's own 21. In one CI run it got
3.5 degrees: its new START came while the clock was still held, so nobody on the
bus could see it, and then the end of the old byte and the new address were on
the line together. Linux logs no error either way. The reads after that are
right.

## Who judges

- **Linux**: its `lm75` and `at24` drivers report the values, and the kernel
  log must have no bus error.
- **GDB**: stock, not patched. It decides when a watchpoint has triggered.
- **sigrok** decodes the recorded lines of both buses (`judge.py`). Its `lm75`
  decoder must read 91 on the controller's side and 21 on the sensor's side of
  the same transfer.

The check can fail: with the two `set var` lines taken out of the session,
four of the seven checks fail (`SESSION=other.gdb TRIES=60`).

## What it does not prove

- **Everything here is a simulation.** The chip is its RTL in Verilator, on
  ideal wires with instant edges, slower than real time. A separate test puts
  slow edges, noise and spikes on the wires, without Linux and GDB
  ([bad wires](../../docs/bad-wires.md)).
- In the sensor run, the LM75, the 24C02 and the bus controller are our own
  models, written from the I2C specification and the data sheets. Linux reaches
  the controller through virtio, which has no timeout. The monitor run has none
  of them.
- **A real controller may lose patience.** I2C sets no limit on a held clock.
  Linux's own bit-banging driver waits one second. SMBus allows a timeout after 25 ms, and some controllers do not support a
  held clock at all. With those, change bytes with a script, not by hand.
- One controller, 7-bit addresses, 100 kHz. The other limits are in
  [programs/i2c_break](../../programs/i2c_break/README.md).

## Files

| File | Does |
|---|---|
| `harness.cpp` | The Verilator model on two buses, with the controller and the two devices. It also holds the serial line of [demos/serial-break](../serial-break/README.md) |
| `board.py` | Talks to the harness, for both demos |
| `vhost_i2c.py` | Gives the guest its I2C adapter (vhost-user) |
| `gdbstub.py` | The GDB remote protocol, for a bus |
| `bench.py` | Joins them, and drives the chip over its host SPI |
| `parport.py` | Gives the guest a parallel port card instead (vfio-user) |
| `session.gdb`, `monitor.gdb`, `patience.gdb` | What GDB is told in each scene |
| `guest-*.sh` | What Linux does in each scene |
| `judge.py` | The checks of each scene |
| `wires.py` | The same bench on bad wires, with the glitch filter off and on |
| `setup.sh` | Builds the harness and finds a kernel, for both demos |
| `run-local.sh` | `run.sh` with unpacked Ubuntu packages |
