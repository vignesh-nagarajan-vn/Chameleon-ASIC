"""The bench of demos/serial-break: two Linux guests, a serial line between
them, the simulated chip in the line, and a GDB on the chip.

    guest A --bytes--> UART --wire--> chip --wire--> UART --bytes--> guest B
                                       ^ host SPI
    GDB ------- remote protocol -------'

    python3 bench.py HARNESS WAVEFILE SOCKET_A SOCKET_B PORT

What GDB sees:

    0x10000000 + n   the n-th byte that A sent. The program counter is the
                     address of the byte that is about to pass. What follows
                     it has left A and waits in the chip, and can be changed.
    0x000 to 0x0ff   a watchpoint here stops when that byte is about to pass
    0x100 to 0xffff  the same for a pair, the earlier byte in the high half:
                     0x0a72 is an r at the start of a line
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'breakpoints'))

from board import ROOT, Board, log            # noqa: E402
from chameleon import asm, host, serialbreak  # noqa: E402
from gdbstub import Stub                      # noqa: E402
from history import Stream                    # noqa: E402

RX, TX = 1, 2                           # engine 0 stays free, for i2c_break
STEP_SLOT = serialbreak.SLOTS - 1
BAUD = 115200
BYTE = 60e6 / BAUD * 10
STREAM = 0x10000000


class Stop:
    """The line rests before the byte at `address`. `key` is that byte and, in
    the high half, the one before it."""
    write = False                       # it changes nothing that GDB can see

    def __init__(self, address, key, clock, original=None):
        self.address, self.key, self.clock = address, key, clock
        self.value, self.original = key & 0xFF, original
        self.shown = False

    def __str__(self):
        return 'byte at 0x%x' % self.address

    def matches(self, address, _):
        return self.key == address if address > 0xFF else self.key & 0xFF == address


class Line(Board):
    def __init__(self, harness, wave):
        super().__init__(harness, wave)
        self.guests = [None, None]          # the writers to A and B
        self.stream = bytearray()           # everything that A sent
        self.changed = {}                   # position: the byte A sent there
        self.head = self.tail = 0
        self.pending, self.watches, self.quiet = None, {}, 0
        self.history = Stream(self)
        self.stub = Stub(self, log)
        self.program = asm.assemble_file(
            os.path.join(ROOT, 'programs', 'uart_break', 'uart_break.cham'))[0]
        self.load()

    def load(self):
        p = self.program
        # Two parts with crystals of their own, 1 % fast and 1 % slow
        self.call('b %f %f' % (60e6 / BAUD * .99, 60e6 / BAUD * 1.01))
        self.write(p.base, p.words)
        for pin in (0, 1):
            self.write(host.xbar_out_addr(pin), [host.route(host.src_engine(TX, pin))])
        for pin in (2, 3):                  # B to A goes straight through
            self.write(host.xbar_out_addr(pin), [host.route(host.src_pass(host.in_pin_ui(pin)))])
        for engine, pin, words in zip((RX, TX), (0, 1), serialbreak.configs(p, BAUD)):
            self.write(host.xbar_in_addr(engine), [host.input_selects([host.in_pin_ui(pin)])])
            self.write(host.engine_addr(engine, host.CFG0), words)
        # Spikes of up to 133 ns do not count (docs/bad-wires.md)
        self.write(host.X_FILTER_UI, list(host.filter_words({host.in_pin_ui(k): 8 for k in range(4)})))
        self.write(host.global_addr(host.G_IRQ_MASK), [1 << TX])
        for engine in (RX, TX):
            self.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])
        log('%d words loaded, the chip is in the serial line' % len(p.words))

    # What the stub needs ----------------------------------------------------
    def arm(self, slot, words=None):
        for address, part in serialbreak.writes(
                *(words or serialbreak.empty(self.program, slot))):
            self.write(address, part)

    def step(self, on):
        self.arm(STEP_SLOT, serialbreak.every_byte(self.program, STEP_SLOT) if on else None)

    def set_watches(self, wanted):
        wanted = {address for address, _ in wanted}
        if len(wanted) > STEP_SLOT or any(address > 0xFFFF for address in wanted):
            return False
        for address in [a for a in self.watches if a not in wanted]:
            self.arm(self.watches.pop(address))
        for address in wanted:
            if address not in self.watches:
                slot = min(set(range(STEP_SLOT)) - set(self.watches.values()))
                self.arm(slot, serialbreak.pair(self.program, slot, address >> 8, address & 0xFF)
                         if address > 0xFF else serialbreak.value(self.program, slot, address))
                self.watches[address] = slot
        return True

    def look(self, address):
        if address <= 0xFFFF:
            return address & 0xFF
        at = address - STREAM
        if 0 <= at < len(self.stream):
            return self.stream[at]
        return 0 if at == len(self.stream) else None    # ends a string

    def change(self, address, data):
        at = address - STREAM
        if not self.pending or address < self.pending.address or at + len(data) > len(self.stream):
            return False                    # it has passed, or it is not here yet
        for k, byte in enumerate(data, at):
            place = (self.tail + k - (self.pending.address - STREAM)) % serialbreak.RING
            self.write(self.program.labels['ring'] + place, [byte])
            self.changed.setdefault(k, self.stream[k])
            self.stream[k] = byte
        return True

    def release(self):
        p, self.pending = self.pending, None
        if not p:
            return
        self.write(host.engine_addr(TX, host.CONTROL), [host.CTRL_STICKY_CLEAR])
        self.write(self.program.labels['hold'], [0])
        self.quiet = 0
        if p.shown:
            log('byte %d: held for %.1f ms of line time' % (p.address - STREAM,
                                                           (self.clock - p.clock) / 60e3))

    def past_events(self):
        if self.pending:
            return self.pending.address - STREAM
        return len(self.stream) - (self.head - self.tail) % serialbreak.RING

    def past_event(self, n):
        before = self.stream[n - 1] if n else 0x0A      # as the program starts
        return Stop(STREAM + n, before << 8 | self.stream[n], None, self.changed.get(n))

    def monitor(self, command):
        return 'nothing to show\n'

    # The clock --------------------------------------------------------------
    def poll(self):
        """Pass bytes between the wire and the guests, and follow the ring."""
        a, b, left_a, left_b, errors = self.call('v').split()
        for guest, data in zip(self.guests, (a, b)):
            if data != '-' and guest:
                guest.write(bytes.fromhex(data))
        assert errors == '0', 'a frame without a stop bit'
        waits = [int(bool(g and g.transport.get_write_buffer_size())) for g in self.guests]
        self.call('f %d %d' % tuple(waits))
        head, self.tail = self.read(self.program.labels['head'], 2)
        moved = head != self.head
        while self.head != head:
            n = (head if head > self.head else serialbreak.RING) - self.head
            self.stream += bytes(self.read(self.program.labels['ring'] + self.head, n))
            self.head = (self.head + n) % serialbreak.RING
        waiting = (self.head - self.tail) % serialbreak.RING
        busy = moved or a != '-' or b != '-' or left_a != '0' or left_b != '0' or waiting
        return moved, waiting, busy

    async def stopped(self):
        """Let everything that A still sends arrive, up to a full ring. GDB's
        condition looks at the next byte, and a busy computer runs A slowly, so
        this takes real time and not only simulated time."""
        clock, still = self.clock, 0
        while still < 3:
            self.call('i %d' % BYTE)
            await asyncio.sleep(0.02)
            still = 0 if self.poll()[0] else still + 1
        _, waiting, _ = self.poll()
        key = self.read(self.program.labels['key'])[0]
        self.pending = Stop(STREAM + len(self.stream) - waiting, key, clock)
        self.stub.frozen()

    async def run(self):
        while True:
            if self.quiet > 20:             # nothing on any wire
                await asyncio.sleep(0.002)
                continue
            self.call('i 2000')
            _, _, busy = self.poll()
            if self.irq and not self.pending:
                await self.stopped()
            self.quiet = 0 if busy and not self.pending else self.quiet + 1
            await asyncio.sleep(0.001 if self.pending else 0)

    async def guest(self, side, reader, writer):
        log('guest %s connected' % 'AB'[side])
        self.guests[side] = writer
        while data := await reader.read(4096):
            self.call('u %d %s' % (side, data.hex()))
            self.quiet = 0
        self.guests[side] = None


async def main(harness, wave, path_a, path_b, port):
    line = Line(harness, wave)
    for side, path in enumerate((path_a, path_b)):
        await asyncio.start_unix_server(lambda r, w, side=side: line.guest(side, r, w), path)
    await asyncio.start_server(line.stub.serve, '127.0.0.1', int(port))
    log('ready: GDB on port %s' % port)
    await line.run()


if __name__ == '__main__':
    asyncio.run(main(*sys.argv[1:]))
