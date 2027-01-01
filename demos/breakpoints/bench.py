"""The bench of demos/breakpoints: one process that joins three outside
programs to the simulated chip.

    QEMU guest --vhost-user--> I2C transfers --> harness (Verilator)
    GDB --------remote protocol--> host SPI ----^

    python3 bench.py HARNESS WAVEFILE SOCKET PORT [parport]

With MONITOR set to the qtest socket of a paused QEMU, the device behind the
chip is that QEMU's monitor. With `parport` the guest gets a parallel port card instead of an I2C adapter
and drives the two lines itself (parport.py).
"""

import asyncio
import os
import socket
import sys

from board import ROOT, Board, log          # noqa: E402
from chameleon import asm, host, wirebreak  # noqa: E402
from gdbstub import Stub                    # noqa: E402
from history import Gap, History             # noqa: E402
from parport import Card                    # noqa: E402
from vhost_i2c import Adapter               # noqa: E402

STEP_SLOT = wirebreak.SLOTS - 1         # the last slot halts and steps
LINEAR = {0x50}                         # devices that count their pointer up
ACCESS = 300                            # clocks between two port accesses, 5 us
UNKNOWN = 1 << 24                       # no pointer was sent to this device
LONG = 1 << 31                          # more than 256 bytes after one pointer


class Byte:
    def __init__(self, device, read, register, index, value, clock):
        self.device, self.read, self.register, self.index = device, read, register, index
        self.original = self.value = value
        self.write = not read
        self.clock = clock
        self.shown = False
        self.address = place(device, register, index)

    def matches(self, address, directions):
        return address == self.address and self.read in directions

    def __str__(self):
        return '%s 0x%06x' % ('read' if self.read else 'write', self.address)


def exists(address, read=False):
    """A 7-bit device, and no register where the device counts its pointer up.
    Nobody answers a read of device 0 on I2C, and the program uses that address
    for "no device" (formal/breakpoints/breakpoints.md, Address Byte 1)."""
    device = address >> 16
    return (device <= 0x7F and not (device in LINEAR and address >> 8 & 0xFF)
            and not (read and device == 0))


def place(device, register, index):
    """`register` is None if the chip has seen no pointer for this device. No
    two places share an address."""
    if register is None:
        return UNKNOWN | device << 16 | index
    if device in LINEAR:
        return device << 16 | register
    if index > 0xFF:
        return LONG | device << 24 | register << 16 | index
    return device << 16 | register << 8 | index


def register(device, pointer, position):
    """Where the byte is: the device's own count if it counts up, else the
    pointer. `position` is None if the pointer went to another device."""
    return position if device in LINEAR or position is None else pointer


class Bus(Board):
    """The chip as its host sees it, plus the queue of Linux transfers."""
    engine, base = 0, 0                 # where the program runs, and its first word
    repairs = ()                        # none, for a test that makes its bus without __init__

    def __init__(self, harness, wave, *arguments):
        super().__init__(harness, wave, *arguments)
        self.queue, self.active = [], None
        self.pending, self.history = None, History()
        self.words, self.changed = [], None     # of the trace; the byte GDB let go
        self.sure = 0                   # up to this event nothing was lost
        self.watches = {}               # (address, read): slot
        self.repairs = []               # the slots in which the chip changes a byte by itself
        self.accesses = 0
        self.stub = Stub(self, log)
        self.program = asm.assemble_file(
            os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham'), self.base)[0]
        self.load()

    def load(self):
        p = self.program
        self.write(p.base, p.words)
        for address, words in wirebreak.full_trace(p, p.base + len(p.words)):
            self.write(address, words)
        for k in range(4):
            src = host.src_engine(self.engine, k)
            self.write(host.xbar_bidir_addr(k), [host.route(src, oe_src=src)])
        self.write(host.xbar_in_addr(self.engine),
                   [host.input_selects([host.in_pin_uio(k) for k in range(4)])])
        self.write(host.X_FILTER_UI,    # see docs/bad-wires.md
                   list(host.filter_words({host.in_pin_uio(k): 8 for k in range(4)})))
        self.write(host.engine_addr(self.engine, host.CFG0), host.cfg_words(
            p.config(), 0x100, in_base=1, in_right=False, out_base=3, out_right=False))
        self.write(host.global_addr(host.G_IRQ_MASK), [1 << self.engine])
        self.write(host.engine_addr(self.engine, host.CONTROL), [host.CTRL_START])
        log('%d words loaded, the chip is between the two buses' % len(p.words))

    # What the stub needs ----------------------------------------------------
    def arm(self, slot, words=None):
        for address, part in wirebreak.writes(*(words or wirebreak.empty(self.program, slot))):
            self.write(address, part)

    def step(self, on):
        self.arm(STEP_SLOT, wirebreak.every_byte(self.program, STEP_SLOT) if on else None)

    def set_watches(self, wanted):
        if len(wanted) > STEP_SLOT - len(self.repairs) or not all(exists(*w) for w in wanted):
            return False
        for key in [k for k in self.watches if k not in wanted]:
            self.arm(self.watches.pop(key))
        for address, read in wanted:
            if (address, read) not in self.watches:
                slot = min(set(range(STEP_SLOT)) - set(self.watches.values()) - set(self.repairs))
                device = address >> 16
                if device in LINEAR:
                    words = wirebreak.breakpoint(self.program, slot, device,
                                                 address & 0xFF, read, linear=True)
                else:
                    words = wirebreak.breakpoint(self.program, slot, device,
                                                 address >> 8 & 0xFF, read, address & 0xFF)
                self.arm(slot, words)
                self.watches[address, read] = slot
        return True

    def look(self, address):
        if self.pending and self.pending.address == address:
            return self.pending.value
        return self.history.value(address, self.history.end)

    def change(self, address, data):
        """Only the byte in flight can still be changed."""
        if len(data) != 1 or not self.pending or self.pending.address != address:
            return False
        self.write(self.program.labels['byte'], [data[0]])
        self.pending.value = data[0]
        return True

    def release(self):
        p, self.pending = self.pending, None
        if not p:
            return
        self.changed = p
        self.write(host.engine_addr(self.engine, host.CONTROL), [host.CTRL_STICKY_CLEAR])
        self.write(host.global_addr(host.G_FLAGS_SET), [wirebreak.RESUME_FLAG])
        if p.shown:
            log('%s: held for %.1f ms of bus time, %s' % (
                p, (self.clock - p.clock) / 60e3, 'passed on as %d' % p.value
                if p.value == p.original else 'changed from %d to %d' % (p.original, p.value)))

    def monitor(self, command):
        if command == 'trace':
            here = self.history.end     # the byte on the live bus is not in it
            if self.stub.at:
                here = min(self.stub.at[0] + 1, here)
            rows = [self.history.event(n) for n in range(max(self.history.first, here - 16), here)]
            return ''.join('%s\n' % e if isinstance(e, Gap) else '%-5s 0x%06x  0x%02x  %3d\n' % (
                'write' if e.write else 'read', e.address, e.value, e.value) for e in rows)
        if command.split()[:1] == ['repair']:
            return self.repair(command.split()[1:])
        return ('monitor trace: the last 16 bytes up to here\n'
                'monitor repair VALUE: from now on the chip itself puts VALUE where this byte is\n'
                'monitor here: which byte this is, and what came if GDB changed it\n'
                'monitor history ADDRESS: the last 32 bytes at an address\n')

    def repair(self, words):
        """From now on the chip changes this byte by itself (demos/live-repair)."""
        sys.path.insert(0, os.path.join(ROOT, 'demos', 'live-repair'))
        import repair
        here = self.pending
        if words == ['off']:
            while self.repairs:
                repair.remove(self, self.repairs.pop())
            return 'The chip changes nothing by itself.\n'
        if len(words) != 1 or not here or here.register is None or self.stub.at:
            return 'Stop at a byte on the live bus first. Then: monitor repair VALUE, or monitor repair off\n'
        free = set(range(STEP_SLOT)) - set(self.watches.values()) - set(self.repairs)
        if not free or here.device in LINEAR:
            return 'This device counts its registers up, which the repair does not follow.\n' if free else 'All slots are in use.\n'
        try:
            value, slot = int(words[0], 0) & 0xFF, min(free)
        except ValueError:
            return 'monitor repair VALUE, with a number, or monitor repair off\n'
        repair.install(self, slot, (here.device, here.register, here.read, here.index), repair.instead_of(here.original, value))
        self.repairs.append(slot)
        self.change(here.address, bytes([value]))
        return ('From now on a %d at byte %d of register 0x%02x of device 0x%02x becomes %d, without GDB. This one too.\n' %
                (here.original, here.index, here.register, here.device, value))

    # The clock --------------------------------------------------------------
    def transfer(self, address, messages, done):
        spec = ' '.join('r%d' % m if read else 'w' + m.hex() for read, m in messages)
        self.queue.append(('x %x %s' % (address, spec), done))

    def drain(self):
        """Move the trace of the bytes that passed into the history."""
        while level := self.read(host.engine_addr(self.engine, host.FIFO_STATUS))[0] >> 2 & 3:
            self.words += self.read(host.engine_addr(self.engine, host.RX_FIFO), level)
        while len(self.words) >= 2:
            device, read, pointer, index, value, position = wirebreak.full_event(*self.words[:2])
            del self.words[:2]
            byte = Byte(device, read, register(device, pointer, position),
                        index, value, self.clock)
            if self.changed:            # the first one after a stop
                assert self.changed.address == byte.address
                byte.original, self.changed = self.changed.original, None
            self.history.add(byte)

    def check(self):
        if self.irq and not self.pending:
            self.drain()                # everything before this byte
            if self.read(host.global_addr(host.G_IRQ_STATUS))[0] >> 8 + self.engine & 1:
                self.words.clear()      # cannot happen while the trace blocks
                self.history.lost_since(self.sure)
            self.sure = self.history.end
            key, position, value = (self.read(self.program.labels[n])[0]
                                    for n in ('key', 'pos', 'byte'))
            device = key >> 9 & 0x7F
            self.pending = Byte(device, bool(key >> 8 & 1),
                                register(device, key & 0xFF, wirebreak.position(position)),
                                key >> 16, value, self.clock)
            self.stub.frozen()

    def lines(self, scl, sda):
        """One access of the guest to its parallel port."""
        levels = self.call('l %d %d %d' % (scl, sda, ACCESS)).split()
        self.accesses += 1
        if self.accesses % 32 == 0:         # a byte takes more accesses than that
            self.drain()
        self.check()
        return [level == '1' for level in levels]

    async def run(self):
        while True:
            if not self.active and self.queue:
                command, self.active = self.queue.pop(0)
                self.call(command)
                log('linux transfer %s' % command[2:])
            if self.pending:
                self.call('i 6000')     # the wire stays frozen while time passes
                await asyncio.sleep(0.001)
            elif self.active:
                self.call('i 2000')
                self.drain()
                self.check()
                if not self.pending and not self.busy:
                    done, self.active = self.active, None
                    self.call('i 3000')
                    self.drain()
                    answer = self.call('r')
                    log('linux transfer %s: %s' % (command[2:], answer))
                    done(answer != 'nak', bytes.fromhex(answer[3:]))
                await asyncio.sleep(0)
            else:
                await asyncio.sleep(0.002)


async def main(harness, wave, path, port, kind='virtio'):
    loop = asyncio.get_running_loop()
    bus = Bus(harness, wave)
    if os.environ.get('MONITOR'):
        bus.call('m ' + os.environ['MONITOR'])
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(path)
    listener.listen(1)
    def guest():
        conn = listener.accept()[0]
        if kind == 'parport':
            Card(conn, loop, bus.lines, log)
        else:
            Adapter(conn, loop, bus.transfer, log)
    loop.add_reader(listener, guest)
    await asyncio.start_server(bus.stub.serve, '127.0.0.1', int(port))
    log('ready: guest on %s, GDB on port %s' % (os.path.basename(path), port))
    await bus.run()


if __name__ == '__main__':
    asyncio.run(main(*sys.argv[1:]))
