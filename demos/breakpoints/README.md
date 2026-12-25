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

It needs these packages once. The demo itself needs no root, and it says what is
missing before it starts:

```bash
sudo apt install qemu-system-x86 busybox-static zstd verilator g++ make gdb python3-venv
python3 -m venv ~/chameleon-venv
~/chameleon-venv/bin/pip install $(grep ^pysigrok test/requirements.txt)
```

It ends with `run.sh: PASS` or `FAIL`. Put `PYTHON=~/chameleon-venv/bin/python` in front of
`bash` if that environment is not active.
It runs on Ubuntu 26.04. With the QEMU 8.2 of Ubuntu 24.04 the guest hangs after
its first transfer.

**To try it yourself**, without Linux and QEMU, there is a GDB prompt on a
simulated bus. It needs GDB, Verilator, make, a C++ compiler and Python 3. The
first start builds the chip, which takes less than a minute. Ubuntu 24.04 is
enough:

```bash
bash demos/breakpoints/play.sh
```

## A run

![One I2C read, recorded on both sides of the chip. The sensor sends 21. GDB stops the bus for 3.5 ms and sets the byte to 91. Linux receives 91 and prints 91000.](../../docs/images/breakpoint.gif)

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
| `continue`, Ctrl-C, `detach` | Run, stop at the next byte, leave the bus alone. After a Ctrl-C on a watched byte, the next `continue` names the watchpoint first |
| `reverse-continue`, `reverse-stepi` | Go back through the bytes that passed ([below](#who-wrote-this-value)) |
| `$pc` | The address of the byte in flight |
| `monitor trace` | The last 16 bytes |
| `monitor here` | Which byte this is, and what came if GDB changed it |
| `monitor history ADDRESS` | The last 32 bytes at that address |
| Address `0x1DD00II` | Byte `II` of a read whose register is not known, because the last pointer the chip saw went to another device. It cannot be watched, and GDB then blames "too many hardware breakpoints" |
| Address `0x80000000` and up | Bytes after the first 256 of one transfer. They cannot be watched either |

GDB conditions work too, because GDB evaluates them itself:
`condition 1 *(unsigned char *) 0x480000 > 30`. The chip compares every byte
against the watchpoints by itself, so the bus is not slowed by the host until
one matches. Three watchpoints fit (an `awatch` takes two). The fourth slot is
for halting and stepping.

- **Always write the `(char *)`.** `rwatch *0x480000` means four bytes to GDB,
  and three fit. GDB then blames "too many hardware breakpoints".
- **Only watchpoints work.** A bus has no code, so `break`, `tbreak` and `until`
  fail.
- **Do not type `record`.** The bus is recorded from the start, and GDB itself
  crashes on `record` here (15.1 and 17.1).
- **Leave `confirm` on.** After two quick Ctrl-C, GDB asks whether to stop
  debugging. With `set confirm off` it answers yes by itself and disconnects.
  The bus runs on.
- **If GDB loses the bus,** `target remote` with the same port brings it back.
  The bus runs on in between.

## Who wrote this value?

A value on the bus is wrong, and the write that did it is long gone. GDB can run
a program backwards if the other end supports it. This one does, for a bus:

```bash
SCENE=reverse bash demos/breakpoints/run.sh
```

In the guest, three small programs share the EEPROM through Linux's own drivers.
One keeps a limit of 80 degrees at register `0x20`. One logs the temperature
below it, and writes one entry too many. One reads the limit and sets the
sensor's alarm. When GDB arrives, all that is over. The limit reads 21, and
Linux has logged nothing. From the run on 2026-12-23, shortened:

```text
(gdb) rwatch *(char *) 0x500020 if *(char *) 0x500020 != '8'
(gdb) continue
Hardware read watchpoint 1: *(char *) 0x500020
Value = 50 '2'
(gdb) delete
(gdb) watch *(char *) 0x500020
(gdb) reverse-continue
The bus stays held. This is the past: it can be read, not changed.
Hardware watchpoint 2: *(char *) 0x500020
Old value = 50 '2'
New value = 56 '8'
(gdb) monitor here
in the past, byte 44 of 52: write 0x500020, 50
(gdb) monitor trace
...
write 0x50001e  0x32   50
write 0x50001f  0x31   49
read  0x480000  0x15   21
read  0x480001  0x00    0
write 0x500020  0x32   50
```

With `ADAPTER=parport` the scene also passes when Linux makes every edge of the
bus itself. That driver waits one second for a held clock, so do not type the
commands by hand there. On a busy machine even the script can take too long, and
the run fails.

The writer had just read the temperature, and had filled the log up to `0x1f`.
It is the log. Then `continue` goes forward to the read that is still waiting on
the wire. GDB gives Linux the right value, and the bus goes on.

**The bus does not run backwards.** Its bytes are recorded as they pass, and GDB
walks through the record. The live bus is held the whole time.

| In GDB | In the past |
|---|---|
| `reverse-continue` | Back to the last byte that a watchpoint stops on. A write is taken back there: its address shows the value from before, as in a program that runs backwards. So "Old value" is the later one |
| `reverse-stepi` | Back by one byte. That byte shows at its address |
| `continue`, `stepi` | Forward the same way, up to the byte on the live bus |
| `print`, `x` | The value at that moment: the last byte seen at the address until then. An address not seen by then cannot be read |
| `set var` | Refused. GDB only says "Cannot access memory". The reason is in the line it printed on the way into the past |
| `detach`, or a lost connection | The live bus is let go |

- **How much is kept:** the last 65,536 bytes since the chip was started, also
  from before GDB came. The values from before that are kept too, but not when
  they were written.
- **No byte is missing.** The chip's trace waits for the host here
  (`wirebreak.full_trace`), so a slow host slows the bus and loses nothing. If
  the chip reports a lost word all the same, the bytes since the last stop are
  replaced by a gap. GDB stops at the gap in both directions, and no value from
  before it is shown after it.
- **A byte that GDB changed** has two values. The history shows the one that was
  passed on, because the receiver acted on it: a changed write is what the
  device now holds. `monitor here` and `monitor history` add what came.
- **`watch` stops on a change,** forwards and backwards. GDB passes over a write
  that puts back the value it saw last. `awatch` stops on every access, and
  `monitor history` lists them all. Do not set `watch` and `rwatch` on the same
  address. GDB then mixes up the two. Use `awatch`.
- **To come back, type `continue`.** GDB says "No more reverse-execution history"
  (GDB 17: "Reached end of recorded history") when it reaches the live bus. That is not an error. The live byte still waits,
  and if a watchpoint wants it, the next `continue` says so. A `stepi 6` that
  gets there after three bytes lets three live bytes go.
- When a step passes a watched write, GDB reports the change with `$pc` already on
  the next byte.
- After a stop on a write, the first `reverse-continue` with a `watch` or an
  `awatch` stays at that write and takes it back.
- The history holds what was on the wire. A byte that the device refused is in
  it too. A value that a device changes by itself shows only once it is read.
  A write that wraps around inside a page of an EEPROM is shown at the addresses
  after the page, because the chip only counts up.

`demos/serial-break` and `demos/usb-break` go back too, by one byte or by one
report of the keyboard.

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
so do not count on the change. Mostly Linux gets the sensor's own 21. In one run
it got the 91 all the same. In some runs it got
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

In the reverse scene GDB names the byte it went back to by its number. The judge
counts the bytes that sigrok finds in the recording of the device's side, looks
for the last write to that register before the wrong read, and compares. This
check has failed too: a session without the first `delete` stops at an earlier
wrong read, and three of the eight checks fail.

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
| `history.py` | The bytes that passed, for the reverse commands |
| `bench.py` | Joins them, and drives the chip over its host SPI |
| `parport.py` | Gives the guest a parallel port card instead (vfio-user) |
| `play.sh`, `play.py` | A GDB prompt on a simulated bus, without Linux |
| `session.gdb`, `reverse.gdb`, `monitor.gdb`, `patience.gdb` | What GDB is told in each scene |
| `guest-*.sh` | What Linux does in each scene |
| `judge.py` | The checks of each scene |
| `wires.py` | The same bench on bad wires, with the glitch filter off and on |
| `setup.sh` | Builds the harness and finds a kernel, for both demos |
| `run-local.sh` | `run.sh` with unpacked Ubuntu packages |
