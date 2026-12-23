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
- The LM75, the 24C02 and the bus controller are our own models, written from
  the I2C specification and the data sheets. Linux reaches the controller
  through virtio, which has no timeout.
- **A real controller may lose patience.** I2C sets no limit on a held clock.
  SMBus allows a timeout after 25 ms, and some controllers do not support a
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
| `session.gdb` | What GDB is told |
| `judge.py` | The seven checks |
| `wires.py` | The same bench on bad wires, with the glitch filter off and on |
| `setup.sh` | Builds the harness and finds a kernel, for both demos |
| `run-local.sh` | `run.sh` with unpacked Ubuntu packages |
