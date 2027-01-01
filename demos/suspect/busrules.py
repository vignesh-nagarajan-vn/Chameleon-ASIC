"""The third way: the rules of I2C itself, read from the wires.

look(lines.txt) needs nothing but the recording. With the program that ran, look(lines.txt, ELF)
also says which line of C made the edge: ../author runs the program a second time and knows
the instruction behind each write to the pins.

What is looked for:

    acknowledge     nobody answers an address, or the device refuses a byte
    bus busy        the recording ends and the bus is not free: no STOP came, or a wire stays low
    data            SDA changes while SCL is high in the middle of a byte
    clock, low, high, setup, start, repeated start, stop, bus free
                    a time is shorter than the standard asks for

The times are those of Fast-mode, or of Standard-mode if the clock is never faster than 100 kHz.
I could not open the standard itself (UM10204). The numbers are from a data sheet that repeats
them for both modes: TLA2024, SBAS846, section 7.6. A faster bus than 400 kHz is not judged by
them, only said.

The chip sits in the middle of the bus, so the recording has edges that the chip made. Times
are only judged where the edge that came too early is one of the program, if the program is
known. Without it, every edge counts.
"""

import pathlib
import sys
from dataclasses import dataclass

HERE = pathlib.Path(__file__).resolve().parent
CLOCKS = 60             # of the board in a microsecond
#          fewer microseconds than this are too few: Standard-mode, Fast-mode
LIMITS = {'clock': (10.0, 2.5), 'low': (4.7, 1.3), 'high': (4.0, 0.6), 'setup': (0.25, 0.1), 'start': (4.0, 0.6),
          'repeated start': (4.7, 0.6), 'stop': (4.0, 0.6), 'bus free': (4.7, 1.3)}
SAYS = {'clock': 'one period of the clock', 'low': 'the clock was low', 'high': 'the clock was high', 'setup': 'data before the clock went up',
        'start': 'from START to the clock', 'repeated start': 'the clock was high before a repeated START',
        'stop': 'the clock was high before STOP', 'bus free': 'from STOP to START'}


@dataclass
class Edge:
    clock: int
    scl: int
    sda: int
    kind: str           # rise, fall, start, stop, data
    rises: int          # of SCL, before this edge
    label: tuple        # the same edge has the same one in the second run


@dataclass
class Finding:
    clock: int
    after: int          # bytes that had passed
    kind: str
    text: str
    edge: Edge
    times: int = 1
    line: str = ''      # file:line, function
    at: tuple = ()      # (file, line) of the whole call stack

    def __str__(self):
        return 'after byte %d, %.3f ms, %s: %s%s%s' % (self.after, self.clock / CLOCKS / 1000, self.kind, self.text,
                                                     ' %d times.' % self.times if self.times > 1 else '', ' ' + self.line if self.line else '')


def edges(levels):
    """levels: [(clock, scl, sda)] for each change."""
    out, scl, sda, rises, seen = [], 1, 1, 0, {}
    for clock, c, d in levels:
        for now, before, wire in ((c, scl, 'scl'), (d, sda, 'sda')) if not (c and not scl) else ((d, sda, 'sda'), (c, scl, 'scl')):
            # When both change at once, SCL goes down first and up last
            if now == before:
                continue
            if wire == 'scl':
                kind, scl = ('rise' if now else 'fall'), now
            else:
                kind, sda = ('data' if not scl else 'stop' if now else 'start'), now
            key = rises, wire, now
            seen[key] = seen.get(key, -1) + 1
            out.append(Edge(clock, scl, sda, kind, rises, (*key, seen[key])))
            rises += kind == 'rise'
    return out


def read(path, scl=0, sda=1):
    rows = [row.split() for row in open(path)]
    rows = [(int(row[0]), int(row[1])) for row in rows if len(row) == 2 and row[0].isdigit() and row[1].isdigit()]
    out, before = [], (1, 1)
    for clock, lines in rows:
        now = lines >> scl & 1, lines >> sda & 1
        if now != before:
            out.append((clock, *now))
        before = now
    return out, rows[-1][0] if rows else 0


def check(events, made=None):
    """made: the labels of the edges that the program made, or None if nobody knows."""
    found, bits, state, passed = [], 0, 'free', 0
    last = {}           # kind: the last edge of that kind
    data, address, reading, first = 0, None, False, False
    rises = [e for e in events if e.kind == 'rise']
    periods = sorted(b.clock - a.clock for a, b in zip(rises, rises[1:]))
    mode = 0 if periods and periods[len(periods) // 20] >= 10 * CLOCKS else 1

    def short(kind, a, b):
        limit = LIMITS[kind][mode]
        if a is None or b.clock - a.clock >= limit * CLOCKS - 1 or made is not None and b.label not in made:
            return                          # one clock is as exact as this recording is
        found.append(Finding(b.clock, passed, kind, '%s for %.2f us, and %s-mode wants %g us.' % (
            SAYS[kind], (b.clock - a.clock) / CLOCKS, ('Standard', 'Fast')[mode], limit), b))

    up = down = changed = begun = ended = None
    for e in events:
        if e.kind == 'rise':
            if state != 'free':
                short('low', down, e)
                short('setup', changed if changed and down and changed.clock >= down.clock else None, e)
                bits += 1
                if bits <= 8:
                    data = data << 1 & 0xFF | e.sda
                    kept = e
                else:
                    if first:
                        address, reading, first, place = data >> 1, data & 1, False, 0
                        if e.sda:
                            found.append(Finding(e.clock, passed, 'acknowledge', 'nobody answers the address 0x%02X.' % address, kept))
                    else:
                        if not reading and e.sda:
                            found.append(Finding(e.clock, passed + (place > 0), 'acknowledge', 'the device 0x%02X refuses the byte 0x%02X.' % (address, data), kept))
                        passed += bool(reading or place)        # the first byte of a write is the register
                        place += 1
                    bits = 0
            if up and bits > 1:
                short('clock', up, e)
            up = e
        elif e.kind == 'fall':
            if state != 'free':
                if begun and up and begun.clock >= up.clock or up is None:
                    short('start', begun, e)
                else:
                    short('high', up, e)
            down, changed = e, None
        elif e.kind == 'data':
            changed = e
        else:
            middle = state != 'free' and (bits > 1 or bits and first)           # the clock goes up once before a STOP
            if middle:
                found.append(Finding(e.clock, passed, 'data', 'SDA changes while SCL is high, after %d bits of a byte. This is a %s.' % (bits, e.kind.upper()), e))
            if e.kind == 'start':
                short('bus free', ended, e) if state == 'free' else short('repeated start', up, e)
                state, begun, ended, first = 'busy', e, None, True
            else:
                if begun and up and up.clock > begun.clock:
                    short('stop', up, e)
                state, ended = 'free', e
            bits = data = 0
    if events and (state != 'free' or not events[-1].scl or not events[-1].sda):
        e = events[-1]
        stuck = [name for name, level in (('SCL', e.scl), ('SDA', e.sda)) if not level]
        found.append(Finding(e.clock, passed, 'bus busy', '%s is low for the rest of the recording.' % ' and '.join(stuck) if stuck else 'no STOP came for the rest of the recording.', e))
    return found


def second(elf, path):
    """(the second run, {label: instruction}) for the edges that the program made."""
    place = str(HERE.parent / 'author')
    if place not in sys.path:
        sys.path.insert(0, place)
    import rewind
    import wire

    class Noted(wire.Recorded):
        """Writes down when the program moved a pin."""
        def __init__(self, items):
            super().__init__(items)
            self.levels, self.by = [], []

        def store(self, cpu, address, value, size):
            was = self.pull | self.device
            super().store(cpu, address, value, size)
            now = self.pull | self.device
            if now != was:
                self.levels.append((len(self.by), not now & wire.SCL, not now & wire.SDA))
                self.by.append(cpu.now)
    bus = Noted(wire.from_file(path))
    run = rewind.Rewind(elf, bus.items, bus=bus)
    return run, {e.label: bus.by[e.clock] for e in edges(bus.levels)}


def look(path, elf=None):
    levels, _ = read(path)
    events = edges(levels)
    run, made = second(elf, path) if elf else (None, None)
    grouped = {}
    for f in check(events, made):
        if made is not None and f.edge.label in made:
            n = made[f.edge.label]
            where = run.place(n)
            if where:
                rows = run.stack(n)
                f.at = tuple(row[:2] for row in rows)
                # Who moved the pin, and for whom. In Zephyr's driver that is plumbing, and place() has left it out
                f.line = ', called from '.join('%s:%d, in %s' % tuple(row[:3]) for row in rows[:1 if f.kind == 'acknowledge' else 3])
        elif made is not None:
            f.line = '(no edge of the program)'
        key = f.kind, f.line, f.text if f.kind in ('acknowledge', 'bus busy', 'data') else ''
        if key in grouped:
            grouped[key].times += 1
        else:
            grouped[key] = f
    return list(grouped.values())


def free(path, limit, why):
    """Every pause between a STOP and the next START that is shorter than `limit` microseconds."""
    out, ended = [], None
    levels, _ = read(path)
    events = edges(levels)
    passed = bytes_before(events)
    wires = [(k, e) for k, e in enumerate(events) if e.kind != 'data']
    said = [(k, e) for (k, e), (_, before), (_, after) in zip(wires[1:-1], wires, wires[2:])
            if not (e.kind == 'start' and after.kind == 'stop' or e.kind == 'stop' and before.kind == 'start')]
    for k, e in said:           # Zephyr's driver sends a START and a STOP with nothing between them. They do not count
        if e.kind == 'stop':
            ended = e
        elif e.kind == 'start' and ended:
            pause = (e.clock - ended.clock) / CLOCKS
            if pause < limit:
                out.append(Finding(e.clock, passed[k], 'bus free', 'only %.1f us from STOP to START. %s' % (pause, why), e))
            ended = None
    return out


def bytes_before(events):
    """For each edge: how many bytes had passed."""
    out, passed, bits, first, place, reading, data = [], 0, 0, False, 0, False, 0
    for e in events:
        out.append(passed)
        if e.kind in ('start', 'stop'):
            bits, first, place, data = 0, e.kind == 'start', 0, 0
        elif e.kind == 'rise':
            bits += 1
            if bits < 9:
                data = data << 1 & 0xFF | e.sda
            else:
                if first:
                    first, reading = False, data & 1
                else:
                    passed += bool(reading or place)
                    place += 1
                bits = 0
    return out


