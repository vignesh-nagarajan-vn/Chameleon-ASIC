"""The bench of demos/breakpoints: one process that joins three outside
programs to the simulated chip.

    QEMU guest --vhost-user--> I2C transfers --> harness (Verilator)
    GDB --------remote protocol--> host SPI ----^

    python3 bench.py HARNESS WAVEFILE SOCKET PORT
"""

import asyncio
import os
import socket
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon import asm, host, wirebreak  # noqa: E402
from gdbstub import Stub                    # noqa: E402
from vhost_i2c import Adapter               # noqa: E402

ENGINE = 0
STEP_SLOT = wirebreak.SLOTS - 1         # the last slot halts and steps
LINEAR = {0x50}                         # devices that count their pointer up


def log(text):
    print('bench: ' + text, flush=True)


class Byte:
    def __init__(self, device, read, register, index, value, clock):
        self.device, self.read, self.register, self.index = device, read, register, index
        self.original = self.value = value
        self.clock = clock
        self.shown = False
        self.address = place(device, register, index)

    def __str__(self):
        return '%s 0x%06x' % ('read' if self.read else 'write', self.address)


def place(device, register, index):
    if device in LINEAR:
        return device << 16 | (register + index) & 0xFF
    return device << 16 | register << 8 | index


class Bus:
    """The chip as its host sees it, plus the queue of Linux transfers."""

    def __init__(self, harness, wave):
        self.sim = subprocess.Popen([harness, wave], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True)
        self.clock = self.irq = self.busy = 0
        self.queue, self.active = [], None
        self.pending, self.seen, self.trace = None, {}, []
        self.watches = {}               # (address, read): slot
        self.stub = Stub(self, log)
        self.program = asm.assemble_file(
            os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham'))[0]
        self.load()

    def call(self, command):
        self.sim.stdin.write(command + '\n')
        self.sim.stdin.flush()
        line = self.sim.stdout.readline()
        if not line:
            raise RuntimeError('the harness stopped')
        clock, irq, busy, answer = line.rstrip('\n').split(' ', 3)
        self.clock, self.irq, self.busy = int(clock), int(irq), int(busy)
        return answer

    def write(self, address, words):
        self.call('s ' + bytes(host.write_frame(address, words)).hex())

    def read(self, address, count=1):
        return host.parse_read(bytes.fromhex(
            self.call('s ' + bytes(host.read_frame(address, count)).hex())), count)

    def load(self):
        assert self.read(host.global_addr(host.G_ID)) == [host.ID]
        p = self.program
        self.write(p.base, p.words)
        for k in range(4):
            src = host.src_engine(ENGINE, k)
            self.write(host.xbar_bidir_addr(k), [host.route(src, oe_src=src)])
        self.write(host.xbar_in_addr(ENGINE),
                   [host.input_selects([host.in_pin_uio(k) for k in range(4)])])
        self.write(host.X_FILTER_UI,    # see docs/bad-wires.md
                   list(host.filter_words({host.in_pin_uio(k): 8 for k in range(4)})))
        self.write(host.engine_addr(ENGINE, host.CFG0), host.cfg_words(
            p.config(), 0x100, in_base=1, in_right=False, out_base=3, out_right=False))
        self.write(host.global_addr(host.G_IRQ_MASK), [1 << ENGINE])
        self.write(host.engine_addr(ENGINE, host.CONTROL), [host.CTRL_START])
        log('%d words loaded, the chip is between the two buses' % len(p.words))

    # What the stub needs ----------------------------------------------------
    def arm(self, slot, words=None):
        for address, part in wirebreak.writes(*(words or wirebreak.empty(self.program, slot))):
            self.write(address, part)

    def step(self, on):
        self.arm(STEP_SLOT, wirebreak.every_byte(self.program, STEP_SLOT) if on else None)

    def set_watches(self, wanted):
        if len(wanted) > STEP_SLOT:
            return False
        for key in [k for k in self.watches if k not in wanted]:
            self.arm(self.watches.pop(key))
        for address, read in wanted:
            if (address, read) not in self.watches:
                slot = min(set(range(STEP_SLOT)) - set(self.watches.values()))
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
        return self.seen.get(address)

    def change(self, value):
        self.write(self.program.labels['byte'], [value])
        self.pending.value = value

    def release(self):
        p, self.pending = self.pending, None
        if not p:
            return
        self.write(host.engine_addr(ENGINE, host.CONTROL), [host.CTRL_STICKY_CLEAR])
        self.write(host.global_addr(host.G_FLAGS_SET), [wirebreak.RESUME_FLAG])
        if p.shown:
            log('%s: held for %.1f ms of bus time, %s' % (
                p, (self.clock - p.clock) / 60e3, 'passed on as %d' % p.value
                if p.value == p.original else 'changed from %d to %d' % (p.original, p.value)))

    def monitor(self, command):
        if command == 'trace':
            return ''.join('%-5s 0x%06x  0x%02x  %3d\n' % row for row in self.trace[-16:])
        return 'monitor trace: the last bytes on the wire\n'

    # The clock --------------------------------------------------------------
    def transfer(self, address, messages, done):
        spec = ' '.join('r%d' % m if read else 'w' + m.hex() for read, m in messages)
        self.queue.append(('x %x %s' % (address, spec), done))

    def drain(self):
        level = self.read(host.engine_addr(ENGINE, host.FIFO_STATUS))[0] >> 2 & 3
        for word in self.read(host.engine_addr(ENGINE, host.RX_FIFO), level) if level else ():
            device, read, register, index, value = wirebreak.event(word)
            address = place(device, register, index)
            self.seen[address] = value
            self.trace.append(('read' if read else 'write', address, value, value))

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
                if self.irq:
                    key, value = (self.read(self.program.labels[n])[0] for n in ('key', 'byte'))
                    self.pending = Byte(key >> 9 & 0x7F, bool(key >> 8 & 1), key & 0xFF,
                                        key >> 16, value, self.clock)
                    self.stub.frozen()
                elif not self.busy:
                    done, self.active = self.active, None
                    self.call('i 3000')
                    self.drain()
                    answer = self.call('r')
                    log('linux transfer %s: %s' % (command[2:], answer))
                    done(answer != 'nak', bytes.fromhex(answer[3:]))
                await asyncio.sleep(0)
            else:
                await asyncio.sleep(0.002)


async def main(harness, wave, path, port):
    loop = asyncio.get_running_loop()
    bus = Bus(harness, wave)
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(path)
    listener.listen(1)
    loop.add_reader(listener, lambda: Adapter(listener.accept()[0], loop, bus.transfer, log))
    await asyncio.start_server(bus.stub.serve, '127.0.0.1', int(port))
    log('ready: guest on %s, GDB on port %s' % (os.path.basename(path), port))
    await bus.run()


if __name__ == '__main__':
    asyncio.run(main(*sys.argv[1:]))
