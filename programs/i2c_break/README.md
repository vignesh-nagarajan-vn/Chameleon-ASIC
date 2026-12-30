# i2c_break

Breakpoints on a live I2C bus. The chip sits between a controller and its
devices and passes every byte on. When a byte matches a breakpoint, both buses
stop with SCL low. The host reads the byte, may change it, and lets the bus go
on. The controller sees a slow device; the device sees a slow controller.
Neither needs any change, because I2C lets a target hold SCL low.

One engine, 230 words of the shared memory, no lane. `tools/chameleon/wirebreak.py` is the
host side: it builds the breakpoints and decodes the trace.

| Engine pin | Line |
|---|---|
| 0, 1 | Upstream SCL and SDA (the controller) |
| 2, 3 | Downstream SCL and SDA (the devices) |

Configure `DIV = 0x100`, `IN_BASE = 1`, `IN_RIGHT = 0`, `OUT_BASE = 3`,
`OUT_RIGHT = 0`. Every line needs a pull-up. The program only pulls a line low
or releases it. Set the glitch filter of the four pins to 8 clocks: without it,
noise on a slow edge counts as a clock ([bad wires](../../docs/bad-wires.md)).

**Breakpoints.** Four slots, `slot0` to `slot3`, of four instructions each.
The host writes the instructions while the bus runs, so a breakpoint is code
and costs no hardware. The program compares three things: the address byte,
the register pointer (the first byte after a write address) and the index of
the byte after that pointer. The index starts again at 0 after every START.
A pointer belongs to the device it was sent to. When another device is read
before it got a pointer of its own, no register breakpoint stops there. The
one exception is a breakpoint on a read of device 0 at register 0: the program
uses that address for "no device". I2C has no device there, and the GDB bridge
refuses it.

| `wirebreak` call | Stops on |
|---|---|
| `breakpoint(p, slot, device, register, read, index)` | One byte of one register |
| `breakpoint(..., linear=True)` | The same register however the transfer reached it, for devices that count their pointer up: also a read that sends no pointer and goes on where the last one ended, and one that goes on from 0xFF to 0 |
| `every_byte(p, slot)` | Every data byte: a single step on the wire |
| `empty(p, slot)` | Nothing |

**At a stop** the engine raises its interrupt. The words at `key` and `byte`
hold the position and the byte. A write stops before the device has seen the
byte; a read stops before the controller has. Write a new value to `byte` if
you want one, clear the interrupt (sticky clear), then set event flag 0.

**Trace.** Every data byte goes to the RX FIFO as address byte, pointer, index
and data, 8 bits each. If the host is too slow the word is dropped and
`RX_OVERFLOW` is set. Write `push block` over `tracepush` to make the bus wait
for the host instead, or `nop` to switch the trace off. `wirebreak.full_trace`
makes it wait and sends two words for each byte, with the whole index and the
register that a device which counts up is at. That needs six more words of
memory. For a device that got no pointer of its own the word at `pos` has
address byte 1, which no device answers to.

**A pointer for each device.** By default the program keeps one pointer, the last one sent to any
device. `wirebreak.positions` adds a table with the pointer of each of the 128 addresses, in 160
more words of memory. Then a read without a pointer stops also after a transfer with another
device, and the trace knows its register. It is proved that this program does not damage the bus
either ([proofs](../../formal/breakpoints/breakpoints.md#a-position-for-each-device)). Which byte
stops is proved without the table, and tested with it.

**Speed.** `halfbit` is the downstream half period in ticks of 4 clocks; set it
before the start. 75 stays under 100 kHz: 86 kHz measured with edges of 0.2 us.
Bytes are stored and forwarded, so a transfer takes about twice as long as on a
direct bus.

**Limits.**

- A controller that gives up when SCL is low for long, as SMBus allows after
  25 ms, will give up at a breakpoint. Plain I2C has no such limit.
- Addresses and pointer bytes are passed on but cannot be breakpoints.
- Without `positions`, a read that sends no pointer does not stop after a
  transfer with a pointer to another device.
- `linear` counts bytes, also one that the device refused, and takes the device
  to have 256 registers. A write that wraps inside a page of an EEPROM is not
  followed.
- One controller: no arbitration, no 10-bit addresses as breakpoints.
- For a controller up to 400 kHz. The chip lets SDA go 0.6 us before SCL, enough
  for the slowest SDA of fast mode and a fast SCL ([slow wires](../../docs/slow-wires.md)).
  At 1 MHz it can let go of both at the same moment, and a slow edge on SDA then
  looks like a STOP.
- If a device holds SDA low when the chip starts, the controller does not see it.
  Nine clocks with SDA high free the device, as on a direct bus.
- START and STOP are found at any bit of a byte, written or read.
- The chip asks the device for a byte before the controller does, because a
  breakpoint must hold it before its first bit. If the controller ends the read
  there, as an SMBus quick read does, the device has sent one byte that nobody
  took. That byte is in the trace, and a breakpoint can stop on it.
- Breakpoints on a register take the pointer to be one byte. In a device with a
  two-byte pointer the second byte counts as data, so different registers look
  the same. A device without registers, such as a port expander, needs
  `every_byte` when it is read: a read without a pointer has no register.

Tests: [test_i2c_break_chip.py](../../test/test_i2c_break_chip.py) through the
chip pins. Each bus has its own sigrok decoder. With no breakpoint both decode
the same transfers. With one, the device sends 21 on its bus and the
controller reads 91 on the other. A test with four devices compares the program with and without `positions`. A random test mixes transfers, breakpoints,
edits, slow devices and bus speeds, and predicts every stop.
