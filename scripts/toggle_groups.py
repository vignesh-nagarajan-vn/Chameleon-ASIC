"""Sort the bits that never toggled in a coverage run into groups.

    python scripts/toggle_groups.py BUILD    (the directory scripts/coverage.sh prints)

The source of the toggle table in docs/coverage/README.md. Bits that are
constant by structure are found first, by propagating the literals of
src/chameleon.v through its assignments. Every other wire counts with the
nearest register (over wires and registers that also have quiet bits). GROUPS
names those registers by hand, so it belongs to one version of the RTL, the
one in docs/coverage/classified.json.
"""
import collections
from pathlib import Path
import re
import sys

import coverage_report

ROOT = Path(__file__).resolve().parents[1]
RTL = ROOT / 'src' / 'chameleon.v'
GROUPS = {
    'Lane TX mark queues': '_4005 _583 _579 _3997 _4320 _4312',
    'Lane bit clocks': '_4160 _4449 _4151 _525 _4440 _432',
    'Lane CRC, sync and control settings':
        '_4989 _4983 _5111 _5105 _4252 _4246 _4541 _4535 _5727 _5222 _4145 _4434 _5003 _5125',
    'Lane MODE bits 12 to 14': '_520 _427',
    'TMO, the WAIT timeout': '_1476 _1479 _1482 _1485',
    'Second call level': '_3724 _3727 _3730 _3733 _1344 _1347 _1350 _1353',
    'First call level, address bits 6 to 9': '_3755 _3758 _3761 _3764',
    'Engine clock dividers': '_686 _689 _692 _695',
    'LD and ST, the held instruction': '_736 _739 _742 _7051',
    'FIFO words': '_2618 _2605 _2579 _2612 _2599 _2573 _1821 _1845 _1839 _1815 _1791',
    'IRQ_CODE': '_2629 _2681 _2641 _2653',
    'CYCLES bits 21 to 31': '_1643',
    'Host SPI address and command': '_964 _3247',
}
NAME = r'\b(_\d+|[a-zA-Z_]\w*)\b'


class Netlist:
    """Every signal of the generated Verilog: its width and what drives it."""

    def __init__(self, text):
        self.width, self.kind, self.values, self.reads = {}, {}, {}, {}
        for kind, high, name in re.findall(
                r'^\s*(wire|reg|input|output)\s+(?:\[(\d+):0\]\s+)?(\w+);', text, re.M):
            self.width[name] = int(high or 0) + 1
        for name, value in re.findall(r'^\s*assign (\w+) = ([^;]*);', text, re.M):
            self.add(name, 'wire', [value], value)
        for edge, body in re.findall(r'^    always @(.*?) begin\n(.*?)^    end$', text, re.M | re.S):
            pairs = re.findall(r'(\w+) <= ([^;]*);', body)
            self.add(pairs[0][0], 'reg' if 'edge' in edge else 'mux',
                     [v for _, v in pairs], body)
        self.readers = collections.defaultdict(list)
        for name, names in self.reads.items():
            for other in names:
                self.readers[other].append(name)
        self.known, self.busy = {'gnd': [0], 'vdd': [1]}, set()

    def add(self, name, kind, values, text):
        self.kind[name] = kind
        self.values[name] = [' '.join(v.split()) for v in values]
        plain = re.sub(r"\d+'[bh]\w+", '', text)
        self.reads[name] = [n for n in re.findall(NAME, plain) if n != name]

    def constant(self, name):
        """Each bit of the signal: 0, 1 or None (not constant)."""
        if name in self.known:
            return self.known[name]
        width = self.width.get(name, 1)
        if name in self.busy or name not in self.values:
            return [None] * width
        self.busy.add(name)
        options = [self.bits(v, width) for v in self.values[name]]
        self.busy.discard(name)
        result = [column[0] if len(set(column)) == 1 else None for column in zip(*options)]
        self.known[name] = result
        return result

    def bits(self, value, width):
        if m := re.fullmatch(r"(\d+)'([bh])([0-9a-fA-F]+)", value):
            number = int(m[3], 2 if m[2] == 'b' else 16)
            return [number >> i & 1 for i in range(int(m[1]))]
        if re.fullmatch(r'\w+', value):
            return self.constant(value)
        if m := re.fullmatch(r'(\w+)\[(\d+)(?::(\d+))?\]', value):
            return self.constant(m[1])[int(m[3] or m[2]):int(m[2]) + 1]
        if m := re.fullmatch(r'\{ ?(.*?) ?\}', value):
            return [b for part in reversed(m[1].split(',')) for b in self.bits(part.strip(), 1)]
        if m := re.fullmatch(r'(\w+) \? (\w+) : (\w+)', value):
            chosen = self.constant(m[1])[0]
            a, b = self.constant(m[2]), self.constant(m[3])
            if chosen is not None:
                return a if chosen else b
            return [x if x == y else None for x, y in zip(a, b)]
        if m := re.fullmatch(r'~ (\w+)', value):
            return [None if b is None else 1 - b for b in self.constant(m[1])]
        if m := re.fullmatch(r'(\w+) ([&|^]) (\w+)', value):
            return [self.gate(m[2], x, y)
                    for x, y in zip(self.constant(m[1]), self.constant(m[3]))]
        return [None] * width

    @staticmethod
    def gate(op, x, y):
        decided = {'&': 0, '|': 1}.get(op)
        if decided is not None and decided in (x, y):
            return decided
        if None in (x, y):
            return None
        return {'&': x & y, '|': x | y, '^': x ^ y}[op]

    def nearest_register(self, name, quiet):
        seen, front = {name}, [name]
        while front:
            for signal in front:
                if self.kind.get(signal) == 'reg':
                    return signal
            step = []
            for signal in front:
                for other in self.reads.get(signal, []) + self.readers[signal]:
                    if other in quiet and other not in seen:
                        seen.add(other)
                        step.append(other)
            front = step
        return None


def main(build):
    coverage_report.classified(ROOT / 'docs/coverage/classified.json', RTL)
    net = Netlist(RTL.read_text())
    points = coverage_report.toggle_bits(build / 'coverage.dat', RTL)
    missed = [bit for bit, hits in points.items() if not max(hits)]
    quiet, fixed = collections.defaultdict(int), 0
    for bit in missed:
        name, _, index = bit.partition('[')
        value = net.constant(name)[int(index.rstrip(']') or 0)]
        fixed += value is not None
        quiet[name] += value is None
    quiet = {name: n for name, n in quiet.items() if n}
    settled = [net.constant(name)[int(index.rstrip(']') or 0)]
               for name, _, index in (b.partition('[') for b in points if max(points[b]))]
    assert 0 not in settled, 'a constant 0 toggled: the constants are wrong'
    print(f'{len(missed)} of {len(points)} bits never toggled')
    print(f'{fixed} are constant ({settled.count(1)} more settled to 1 at time 0)')
    group = {r: g for g, names in GROUPS.items() for r in names.split()}
    table = collections.defaultdict(lambda: [0, 0])
    for name, count in quiet.items():
        register = net.nearest_register(name, quiet)
        where = group.get(register, 'Other registers' if register else 'No such register nearby')
        table[where][net.kind.get(name) != 'reg'] += count
    print(f'\n{"":40} register bits   wires')
    for where, (regs, wires) in sorted(table.items(), key=lambda t: -sum(t[1])):
        print(f'{where:40} {regs:13} {wires:7}')
    print(f'{"Total":40} {sum(r for r, _ in table.values()):13} '
          f'{sum(w for _, w in table.values()):7}')


if __name__ == '__main__':
    sys.setrecursionlimit(100000)
    main(Path(sys.argv[1]))
