"""A bus whose protocol the chip has learned from the wire, for ../rewind.py.

The recording is a list of edges: (clock, level). The learned data sheet turns them into frames
and values (protogen/wire.py). In the second run every write to the pin is known, so each chip
on the line has an instruction, and the sheet says which chips a bit of the payload changes.
"""

import pathlib
import sys
from bisect import bisect_right

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'tools')]
import rewind                               # noqa: E402
import wire                                 # noqa: E402
from cpu import BRANCH, START, Stop, M      # noqa: E402
from chameleon.protogen import sheet as sheets, wire as sheet_wire  # noqa: E402

CLOCK = 60e6


def chips(edges, sheet):
    """[(text, [place in `edges` and how far into the run])] for each frame. edges: [(clock, level)],
    the first with the level before. The text starts in idle."""
    idle, chip, frames, text, places = sheet['idle'], CLOCK / sheet['chip_rate'], [], '', []
    far = max(sheet['gap'] - 1, sheets.max_run(sheet) + 1)
    for n in range(1, len(edges)):
        at, level = edges[n]
        length = edges[n + 1][0] - at if n + 1 < len(edges) else float('inf')
        if level == idle and length > far * chip:
            frames.append((str(idle) * 16 + text + str(idle) * 12, [None] * 16 + places + [None] * 12))
            text, places = '', []
            continue
        many = round(length / chip) if length != float('inf') else 1
        text += str(level) * many
        places += [at + (k + .5) * length / many for k in range(many)]
    return frames


class Learned(wire.Listened):
    """One pin, and the frames that the chip has heard."""

    def __init__(self, edges, sheet):
        self.sheet = sheet
        self.expected = [text for text, _ in chips(edges, sheet)]
        super().__init__(self.expected)
        self.writes, self.level = [], sheet['idle']
        self.edges = [(0, sheet['idle'])]
        self.units = []                     # (frame, unit, value, [the writes behind each bit])

    def pause(self):
        """Clocks for one look at the clock. Between two messages the program does nothing else."""
        rest = self.writes and self.now() - self.writes[-1][0] > 3 * CLOCK / self.sheet['chip_rate']
        return 2000 if rest else 40

    def store(self, cpu, address, value, size):
        if address != wire.PINS:
            raise Stop('the program writes to 0x%x, and nothing is known about that place' % address)
        self.now = lambda: len(cpu.pcs) + cpu.cycles
        now, level = len(cpu.pcs) + cpu.cycles, 1 - (value & 1)
        if level == self.level and level == self.sheet['idle'] and now - self.edges[-1][0] > self.sheet['gap'] * CLOCK / self.sheet['chip_rate']:
            self.writes.append((now, cpu.now))      # the line rests, and nothing ends here
            return
        self.writes.append((now, cpu.now))
        if level != self.level:
            self.edges.append((now, level))
            self.level = level

    def finish(self):
        """After the run: the frames, and the writes behind each bit of the payload."""
        found = chips(self.edges, self.sheet)
        for n, (text, places) in enumerate(found):
            if n >= len(self.expected) or text != self.expected[n]:
                raise Stop('message %d of the second run is another one than in the recording' % (n + 1))
            user, payload, end = sheet_wire.receive(self.sheet, text)
            mine = sheet_wire.send(self.sheet, user, payload)
            begin = end - len(mine)
            width = sheets.payload(self.sheet)['bits']
            for unit, value in enumerate(payload):
                behind = []
                for bit in range(width):
                    other = sheet_wire.send(self.sheet, user, payload, (unit, bit))
                    k = next(k for k, (a, b) in enumerate(zip(mine, other)) if a != b)
                    at = places[begin + k]
                    behind.append(None if at is None else self.writes[bisect_right(self.writes, (at, 1 << 62)) - 1][1])
                order = sheets.payload(self.sheet)['order']
                self.units.append((n, unit, sheet_wire.wire_order(value, width, order), behind))
                self.sent.append((('W', value), behind))
        if len(found) != len(self.expected):
            raise Stop('the second run sends %d messages, and the recording has %d' % (len(found), len(self.expected)))

    @property
    def done(self):
        return True


class Rewind(rewind.Rewind):
    def __init__(self, elf, edges, sheet, plumbing=('driver.c',)):
        self.others = None
        super().__init__(elf, Learned(edges, sheet), plumbing=(*rewind.PLUMBING, *plumbing))
        if self.problem is None:
            try:
                self.bus.finish()
            except (Stop, sheet_wire.Bad) as problem:
                self.problem = str(problem)

    def maker(self, k):
        _, _, text, behind = self.bus.units[k]
        if None in behind:
            raise rewind.Unknown('a bit of this value has no edge of its own')
        # Nobody can hear from the wire from which end a program reads a byte, or if a 1 is a 1 for it
        other = ''.join('10'[int(b)] for b in text)
        for limit in 400, 6000:
            for bits in (None,) if self.other_values() else (text, other):
                for turned in False, True:
                    n = self.unit_of(behind, bits[::-1] if turned and bits else bits, turned, limit)
                    if n is not None:
                        return n
        raise rewind.Unknown('no instruction of the second run has this value')

    def other_values(self):
        """The learner can take a fixed pattern, which the sender lays over its bits, for a part of the
        values. Then no value of the sheet is in the program. In that case the value does not count, and
        only the way of its bits does. Decided once, from eight values of the recording."""
        if self.others is None:
            self.others = False
            some = self.bus.units[::max(1, len(self.bus.units) // 8)][:8]
            hits = 0
            for _, _, text, behind in some:
                flipped = ''.join('10'[int(b)] for b in text)
                hits += None in behind or any(self.unit_of(behind, bits[::-1] if turned else bits, turned, 400) is not None
                                              for bits in (text, flipped) for turned in (False, True))
            self.others = 2 * hits < len(some)
        return self.others

    def unit_of(self, stores, text, turned, limit):
        """As slice.byte_of, with two differences. Chips come out of a table, so an address counts
        too. And in a code with symbols of several bits, all of them decide about its chips."""
        size, cut = len(stores), self.slice
        step, common = self.bus.sheet['code']['bits'], None
        for j, store in enumerate(stores):
            want = 0
            for i in range(j - j % step, j - j % step + step):
                want |= 1 << (i if turned else size - 1 - i)
            todo, seen, exact = [(store, 1)], set(), set()
            while todo and len(seen) < limit:
                n, mask = todo.pop(0)
                if (n, mask) in seen or n == START:
                    continue
                seen.add((n, mask))
                if mask == want and cut.op(n)[0] not in BRANCH and self.cpu.values[n] is not None and (text is None or self.cpu.values[n] & (1 << size) - 1 == int(text, 2)):
                    exact.add(n)
                parts = cut.operands(n, mask, strict=True)
                fixed = all(role != 'value' for _, _, role in parts)      # a table: what it gives depends on the row
                todo += [(d, m) for d, m, role in parts if role == 'value' or role == 'address' and fixed]
                todo += [(b, M) for b in [cut.decides(n), *cut.skipped(n)] if b is not None]
            common = exact if common is None else common & exact
        return max(common) if common else None
