"""What was on the bus, and a bus for the second run that plays it back.

A recording is a list of what sigrok would print for I2C:

    ('S',)                  START, also a repeated one
    ('W', value, answer)    a byte from the processor. answer: the device acknowledged
    ('R', value)            a byte from the device
    ('P',)                  STOP

`from_edges` reads it from the levels of the two wires. `from_trace` takes the
trace of programs/i2c_break, which has the data bytes with device, register and
index, and no acknowledges: a byte in it was acknowledged.

`Clocked` and `Serial` are for SPI and UART with the chip only listening. There a
recording is the list of the bytes that the program sent.
"""

from cpu import Stop

PINS, SCL, SDA = 0x40000000, 1, 2


class Differs(Stop):
    """The second run did something else than the recording."""

    def __init__(self, number, recorded, sent):
        self.number, self.recorded, self.sent = number, recorded, sent
        super().__init__('byte %d of the second run is %s, and the recording has %s' % (
            number, text(sent), text(recorded)))


def text(item):
    if item is None:
        return 'nothing more'
    if item[0] in 'WR':
        return '%s 0x%02X' % ({'W': 'written', 'R': 'read'}[item[0]], item[1])
    return {'S': 'a START', 'P': 'a STOP'}[item[0]]


def from_edges(levels):
    """levels: (scl, sda) after each change."""
    out, bits, reading, first = [], None, False, False
    scl, sda = 1, 1
    for c, d in levels:
        if scl and c and d != sda:
            if not d:
                out.append(('S',))
                bits, first, reading = [], True, False
            else:
                if out and out[-1] == ('S',):
                    out.pop()               # nothing was said
                elif bits is not None:
                    out.append(('P',))
                bits = None
        elif c and not scl and bits is not None:
            bits.append(d)
            if len(bits) == 9:
                value = int(''.join(map(str, bits[:8])), 2)
                out.append(('R', value) if reading and not first else ('W', value, not bits[8]))
                if first:
                    reading, first = bool(value & 1), False
                bits = []
        scl, sda = c, d
    return out


def from_file(path, scl=0, sda=1):
    """The file of a bench: "CLOCK LINES" for each change. The processor's side is on lines 0 and 1,
    the device's on 2 and 3."""
    rows = [row.split() for row in open(path)]
    lines = [int(row[1]) for row in rows if len(row) == 2 and row[0].isdigit() and row[1].isdigit()]
    return from_edges([(n >> scl & 1, n >> sda & 1) for n in lines])


class Bits:
    """The electrical side: two pins that can only pull low, and one device."""
    bit, last_first = SDA, False

    def __init__(self):
        self.pull = self.device = 0
        self.bits, self.edges, self.state = 0, [], 'idle'
        self.sent = []                      # (item, the instructions that made its edges)
        self.data, self.begun = 0, None

    def load(self, cpu, address, size):
        if address != PINS:
            raise Stop('the program reads 0x%x, and nothing is known about that place' % address)
        cpu.inputs[len(cpu.pcs) - 1] = len(self.sent)
        return 3 & ~(self.pull | self.device)

    def store(self, cpu, address, value, size):
        if address != PINS:
            raise Stop('the program writes to 0x%x, and nothing is known about that place' % address)
        was = self.pull | self.device
        self.pull = value & 3
        level = self.pull | self.device
        if not was & SCL and not level & SCL and (was ^ level) & SDA:
            self.end() if was & SDA else self.start()
        elif was & SCL and not level & SCL and self.state != 'idle':
            self.rise(cpu, not level & SDA)
        elif level & SCL and not was & SCL and self.state != 'idle':
            self.fall()

    def start(self):
        self.begun = True                   # written down with the first byte: Zephyr's driver
        self.state, self.bits, self.edges, self.data = 'address', 0, [], 0

    def end(self):
        if self.begun is False:             # begins with a START and a STOP that say nothing
            self.note(('P',))
        self.state = 'idle'

    def rise(self, cpu, level):
        self.bits += 1
        if self.bits <= 8:
            self.data = self.data << 1 & 0xFF | level
            self.edges.append(cpu.now)
            if self.bits == 8 and self.begun:
                self.begun = False
                edges, self.edges = self.edges, []
                self.note(('S',))
                self.edges = edges
            if self.bits == 8 and self.state != 'read':
                self.note(('W', self.data, None))
                self.answer = self.acknowledge()
                item, edges = self.sent[-1]
                self.sent[-1] = ('W', self.data, self.answer), edges
        elif self.state == 'read':
            self.note(('R', self.data))
            self.more = not level

    def fall(self):
        self.device = 0
        if self.bits == 8 and self.state != 'read':
            self.device = SDA if self.answer else 0
        elif self.bits == 9:
            if self.state == 'address':
                self.state = 'read' if self.data & 1 and self.answer else 'write'
                self.more = True
            self.bits, self.edges, self.data = 0, [], 0
            if self.state == 'read' and self.more:
                self.next = self.give()
        if self.state == 'read' and self.bits < 8 and self.more:
            self.device = 0 if self.next >> 7 - self.bits & 1 else SDA

    def note(self, item):
        self.check(item)
        self.sent.append((item, self.edges))


class Recorded(Bits):
    """Answers from the full recording, and compares everything."""

    def __init__(self, items):
        super().__init__()
        self.items = items

    def here(self):
        return self.items[len(self.sent)] if len(self.sent) < len(self.items) else None

    def check(self, item):
        if item[0] == 'R':
            return
        recorded = self.here()
        if recorded is None or recorded[:2] != item[:2]:
            raise Differs(len(self.sent) + 1, recorded, item)

    def acknowledge(self):
        return self.items[len(self.sent) - 1][2]

    def give(self):
        recorded = self.here()
        if recorded is None or recorded[0] != 'R':      # the last one was not finished in the recording
            raise Differs(len(self.sent) + 1, recorded, ('R', 0))
        return recorded[1]

    @property
    def done(self):
        return len(self.sent) == len(self.items)


class Traced(Bits):
    """Answers from the trace of the chip: (device, read, register, index, value)."""

    def __init__(self, events):
        super().__init__()
        self.events, self.passed = events, 0
        self.target = self.place = None
        self.numbers = []                   # of the data bytes: their place in `sent`

    def here(self):
        return self.events[self.passed] if self.passed < len(self.events) else None

    def check(self, item):
        event = self.here()
        if item[0] == 'W' and self.state == 'write' and self.place == 'data':
            if event is None or event[1] or event[0] != self.target or event[4] != item[1]:
                raise Differs(len(self.sent) + 1, event and ('RW'[not event[1]], event[4]), item)
            self.numbers.append(len(self.sent))
            self.passed += 1
        elif item[0] == 'W' and self.state == 'write':
            self.place = 'data'
            if event and not event[3] and event[2] is not None and event[0] == self.target and event[2] != item[1]:
                raise Differs(len(self.sent) + 1, ('W', event[2]), item)
        elif item[0] == 'W':
            self.target, self.place = item[1] >> 1, 'register'

    def acknowledge(self):
        event = self.here()
        return self.state != 'address' or event is not None and event[0] == self.target

    def give(self):
        event = self.here()
        if event is None or not event[1] or event[0] != self.target:
            return 0xFF                     # the chip asks for one byte more than the processor takes
        self.numbers.append(len(self.sent))
        self.passed += 1
        return event[4]

    @property
    def done(self):
        return self.passed == len(self.events)


class Listened:
    """Two pins that the program writes, and nobody answers. `bytes` is what the chip heard."""
    bit, last_first = 2, False              # which pin has the data, and which bit comes first

    def __init__(self, heard):
        self.heard, self.sent = heard, []
        self.pull = 0

    def load(self, cpu, address, size):
        raise Stop('the program reads 0x%x, and nothing is known about that place' % address)

    def store(self, cpu, address, value, size):
        if address != PINS:
            raise Stop('the program writes to 0x%x, and nothing is known about that place' % address)
        self.write(cpu, value & 3)
        self.pull = value & 3

    def note(self, value, edges):
        n = len(self.sent)
        recorded = ('W', self.heard[n]) if n < len(self.heard) else None
        if recorded != ('W', value):
            raise Differs(n + 1, recorded, ('W', value))
        self.sent.append((('W', value), edges))
        if self.done:
            raise Done()

    @property
    def done(self):
        return len(self.sent) == len(self.heard)


class Done(Stop):
    """Everything in the recording came again. What the program does later is not in it."""


class Clocked(Listened):
    """SPI, mode 0: a bit counts when the clock on pin 0 goes up. The data is on pin 1, highest bit first."""
    def __init__(self, heard):
        super().__init__(heard)
        self.edges, self.data = [], 0

    def write(self, cpu, pull):
        if self.pull & 1 and not pull & 1:
            self.edges.append(cpu.now)
            self.data = self.data << 1 & 0xFF | (not pull >> 1 & 1)
            if len(self.edges) == 8:
                edges, self.edges = self.edges, []
                self.note(self.data, edges)


class Serial(Listened):
    """UART, 8N1, on pin 0: each bit is looked at in its middle. `bit_time` in clocks."""
    bit, last_first = 1, True

    def __init__(self, heard, bit_time):
        super().__init__(heard)
        self.time, self.begun, self.writes = bit_time, None, []

    def write(self, cpu, pull):
        now = len(cpu.pcs) + cpu.cycles
        if self.begun is None:
            if pull & 1 and not self.pull & 1:
                self.begun, self.writes = now, []
            else:
                return
        self.writes.append((now, pull & 1, cpu.now))
        if now - self.begun > 8.5 * self.time:
            bits = [[w for w in self.writes if w[0] - self.begun <= (k + 1.5) * self.time][-1] for k in range(8)]
            self.begun = None
            self.note(sum((not low) << k for k, (_, low, _) in enumerate(bits)), [n for _, _, n in bits])
