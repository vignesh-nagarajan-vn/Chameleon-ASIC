# 18. Breakpoints for Wires

**What it shows.** Linux reads a temperature sensor. GDB stops that read in
the middle, on the wire, changes 21 to 91 and lets it go on. Linux reports 91
degrees and no error. The chip was in between the whole time.

**Why it is allowed.** On an I2C bus every device may hold the clock line low
to say "wait". Slow devices do it all the time. The chip uses it on purpose:
it plays a slow device towards Linux and a slow controller towards the sensor.
Both wait, and neither knows why.

**What the chip does with each byte.**

1. It takes a byte from one side and holds that side's clock.
2. It compares the byte's address with the breakpoints.
3. If one matches, it raises the interrupt and waits for the host.
4. It sends the byte, perhaps changed, to the other side.
5. It brings the answer (the acknowledge bit) back and releases the clock.

So an acknowledge is always the device's own. The chip never makes one up.

**A breakpoint is code.** There is no breakpoint hardware on the chip. The
program has four gaps of four instructions. The host writes a comparison into
a gap while the bus runs. It writes the first instruction last, so a
half-written breakpoint can never run.

**Why GDB.** Everybody who debugs hardware knows it, and nobody has to learn a
new tool. GDB thinks it talks to a processor. Device registers look like
memory, and a watchpoint means "stop when this register is on the wire".

**The bug worth knowing.** After a transfer ends, the chip has to end it on
the second bus as well, which takes three waits. Linux may start the next
transfer before that is done. The first version missed the first bit then. Now
the chip watches the first bus during those waits and holds its clock the
moment it moves.

**What bad wires taught.** A line rises slowly on I2C, because only a resistor
pulls it up. With a little noise on that slow edge, the chip sees several edges
and counts several clocks. The crossbar's glitch filter, set to 8 clocks,
removes that. The demo first ran with the filter off, and nobody noticed,
because the simulated wires were perfect. [bad-wires.md](../bad-wires.md) has
the numbers.

**Who made the other ends.** At first the bus controller, the sensor and the
EEPROM were my own models. If I had misread the I2C rules, the chip and the
models could be wrong in the same way. So there is a second run without them.
Linux drives the two lines itself, through a parallel port, as people did with
PC printer ports. The device is the monitor of a graphics card in another QEMU.
GDB changes its name to `GDB was here`, and corrects the checksum.

**What happens when a stop takes too long.** That Linux driver waits one
second for a held clock. After 2.5 seconds it had given up and asked again. The
second answer was not edited, so the change was lost, and Linux did not
complain. In some runs it even got a wrong value, because the end of the held byte
ran into its second question. The chip found its way back at the next START.

**The same on a serial line.** A serial line may rest between two bytes for as
long as it likes. So the chip takes each byte in, keeps up to 63 of them, and
sends them on. At a breakpoint it stops sending. The other side sees a slow
typist. When the store is nearly full, the chip tells the sender to wait with
the flow control line, which is there for exactly that. Because a whole
command can wait in the chip, GDB can read it before the first letter gets out.
In [the demo](../../demos/serial-break/README.md) a laptop types `rm -rf /data`
and the server gets `ls -rl /data`.

This one needs two engines, because the chip has to receive and send at the
same time. The I2C program needs one, so both fit on the chip together. The
fourth engine must stay idle: the host reaches the memory only in the time of
an engine that is stopped.

**The same in a USB cable.** USB has no line to hold and no pause between
bytes. But the computer always asks first, and a device may answer NAK: "nothing
yet, ask again". Keyboards say it all day. So the chip takes the keyboard's
report, keeps it, and says NAK to the computer until GDB lets the report go. In
[the demo](../../demos/usb-break/README.md) the report is the Enter key behind
`rm -rf /data`, and GDB makes it Ctrl+C.

The chip is a device on one side and a host on the other. It passes on what it
does not understand, so Linux finds the keyboard and not the chip. A held
keyboard would fall asleep after 3 ms without a sign of life, so the chip gives
it one every millisecond. This takes three engines and both lanes. Each lane
sends and receives, which no program had tried before.

**What it does not show.** It is a simulation. A person needs
seconds to type a command. Some real controllers give up after 25 ms, and
Linux's own bit-banging driver after one second.

**Words to use.** "It freezes the bus with the bus's own rule for waiting."
Not "it hacks the bus", and not "no controller will notice": some have a
timeout.

Files: [programs/i2c_break](../../programs/i2c_break/README.md),
[demos/breakpoints](../../demos/breakpoints/README.md),
[test_i2c_break_chip.py](../../test/test_i2c_break_chip.py). For the serial
line: [programs/uart_break](../../programs/uart_break/README.md),
[demos/serial-break](../../demos/serial-break/README.md),
[test_uart_break_chip.py](../../test/test_uart_break_chip.py). For USB:
[programs/usb_break](../../programs/usb_break/README.md),
[demos/usb-break](../../demos/usb-break/README.md),
[test_usb_break_chip.py](../../test/test_usb_break_chip.py).
