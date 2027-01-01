"""Who computed this byte?

    python3 demos/author/rewind.py PROGRAM.elf RECORDING            the bytes of the recording
    python3 demos/author/rewind.py PROGRAM.elf RECORDING 18         the chain behind byte 18
    python3 demos/author/rewind.py PROGRAM.elf RECORDING 18 --right 0x38

The call stack of demos/wire-to-code shows who SENT a byte. This goes on from there.
The program runs a second time, here, in a processor made of Python (cpu.py). What it
read from the bus comes from the recording, so it does the same again. Then the byte is
followed backwards: from the wire to the register, to the memory, to the instruction
that made the value, and to its line of C.

The second run has to send what the recording has, byte by byte. If one byte is
another one, the answer is "I do not know".

RECORDING is a file of a bench, "CLOCK LINES" for each change of the wires, or the
trace of the chip as JSON: [[device, read, register, index, value], ...]. For SPI and UART,
where the chip only listens, it is the file of listen.py.
With --right, only the bits that are wrong are followed. With --register, the question is
why the byte went to this register.

PROGRAM.elf does not have to be the file that ran. It can be another build of the same source,
for example without optimization, where every value is computed on its own line. Whether it may
stand in for the first one is decided by the recording: it has to send the same bytes.
"""

import argparse
import heapq
import json
import sys
from dataclasses import dataclass

import wire
from cpu import BRANCH, LOAD, M, START, STORE, Cpu, Stop
from image import Image
from slice import Slice

# The way to the pins. A line in one of these is never an answer: the call above it is.
PLUMBING = ('i2c_bitbang.c', 'drivers/i2c/', 'include/', 'generated/', 'shim', 'target.c', 'board.c', 'start.S', 'end.c',
            'libc/', 'wires.c')
STEPS, FAR = 8, 9


@dataclass
class Step:
    kind: str           # sent, made, constant, table, stored, read, chosen
    file: str
    line: int
    function: str
    value: int = None
    more: str = ''
    at: int = None      # the instruction of the second run
    stacked: bool = False
    makes: bool = False     # a value begins here: computed, a number, a table, a first value, a byte from the bus

    def __str__(self):
        said = {'sent': 'sent', 'made': 'computed', 'constant': 'the number', 'table': 'from the table', 'stored': 'stored',
                'read': 'read from the bus', 'chosen': 'chosen by the condition', 'start': 'from the first value of'}[self.kind]
        value = '' if self.value is None or self.kind in ('chosen',) else ' 0x%02X' % self.value
        more = ' ' + self.more if self.more else ''
        if self.makes and self.kind in ('sent', 'stored'):
            said = {'sent': 'computed and sent', 'stored': 'computed and stored'}[self.kind]
        return '%s%s%s at %s:%d, in %s' % (said, more if self.kind in ('table', 'start') else value,
                                           value if self.kind in ('table', 'start') else more, self.file, self.line, self.function)


class Unknown(Exception):
    """There is no answer, and why."""


class Rewind:
    def __init__(self, elf, recording, plumbing=PLUMBING, until=('finished',), bus=None):
        self.image, self.plumbing = Image(elf), plumbing
        self.bus = bus or recording if isinstance(recording, wire.Listened) else bus or (wire.Traced if recording and len(recording[0]) == 5 else wire.Recorded)(recording)
        self.cpu, self.problem = Cpu(self.image.segments, self.bus), None
        try:
            self.cpu.run({self.image.symbols[name] for name in until if name in self.image.symbols})
            if not self.bus.done:
                self.problem = 'the second run ended after %d of the things on the bus, and the recording has more' % len(self.bus.sent)
        except Stop as problem:
            self.problem = str(problem)
            if self.bus.done:               # everything in the recording was the same. It ends before the program does
                self.problem = None
        self.slice = Slice(self.image, self.cpu)
        self.data = max((start + size for start, size, _ in self.image.functions), default=0)   # code comes first in the memory

    def bytes(self):
        """The data bytes as GDB counts them: no addresses, and no register numbers.
        [(place in bus.sent, 'W' or 'R', device, register, index, value)]"""
        if isinstance(self.bus, wire.Listened):
            return [(k, 'W', None, None, k, item[1]) for k, (item, _) in enumerate(self.bus.sent)]
        rows, pointers, expect, index = [], {}, None, 0
        for k, (item, _) in enumerate(self.bus.sent):
            if item[0] == 'S':
                expect = 'address'
            elif item[0] == 'P':
                continue
            elif expect == 'address':
                device, index, expect = item[1] >> 1, 0, 'data' if item[1] & 1 else 'register'
            elif expect == 'register':
                pointers[device], expect = item[1], 'data'
            else:
                rows.append((k, item[0], device, pointers.get(device), index, item[1]))
                index += 1
        return rows

    def pointer(self, k):
        """The place of the register number in front of data byte k: in the same message, or in the one before a read."""
        for n in range(k - 1, 0, -1):
            if self.bus.sent[n - 1][0][0] == 'W' and self.bus.sent[n - 2][0][0] == 'S' and not self.bus.sent[n - 1][0][1] & 1:
                return n
        raise Unknown('there is no register number in front of this byte')

    # Places -------------------------------------------------------------------
    def own(self, file):
        return file and not any(part in '/' + file for part in self.plumbing)

    def place(self, n):
        """(file, line, function, was it this very instruction) of the nearest code that is not plumbing."""
        pc, frame, here = self.cpu.pcs[n], self.cpu.frames[n], True
        while True:
            for file, line, function in self.image.places(pc):
                if self.own(file):
                    return file, line, function, here
                here = False
            if frame.parent is None or frame.call is None:
                return None
            pc, here = self.cpu.pcs[frame.call], False
            frame = frame.parent

    def stack(self, n):
        """The call stack at instruction n, innermost first, without the plumbing."""
        rows, pc, frame = [], self.cpu.pcs[n], self.cpu.frames[n]
        while True:
            rows += [place for place in self.image.places(pc) if self.own(place[0])]
            if frame.parent is None or frame.call is None:
                return rows
            pc, frame = self.cpu.pcs[frame.call], frame.parent

    def maker(self, k):
        """The instruction that has byte k of the bus as a value."""
        item, edges = self.bus.sent[k]
        if item[0] != 'W':
            raise Unknown('the device sent this byte, not the program')
        found = self.slice.byte_of(edges, self.bus.bit, self.bus.last_first) if len(edges) == 8 else edges[0] if edges else None
        if found is None:
            raise Unknown('no instruction of the second run has this byte as a value')
        return found

    # The chain ----------------------------------------------------------------
    def chain(self, k, right=None, steps=STEPS):
        """The steps behind byte k of the bus, from the wire backwards."""
        self.cut = False
        if self.problem:
            raise Unknown(self.problem)
        item, edges = self.bus.sent[k]
        start, cpu, out = self.maker(k), self.cpu, []
        stack = self.stack(edges[0])
        stacked = {(f, l) for f, l, _ in stack}
        if stack:
            out.append(Step('sent', *stack[0], item[1], at=edges[0], stacked=True))
        mask = 0xFF if right is None else (item[1] ^ right) & 0xFF or 0xFF
        todo, seen = [(0, -start, start, mask, True)], {}      # True: on the way of the value itself

        def add(kind, n, value=None, more='', place=None):
            place = place or self.place(n)
            makes = data and kind in ('made', 'constant', 'table', 'start', 'read')
            same = place and next((s for s in out if (s.file, s.line) == place[:2]), None)
            if same:
                same.makes |= makes and not any(s.makes for s in out[out.index(same):])
            elif place:
                out.append(Step(kind, *place[:3], value, more, n, place[:2] in stacked, makes))

        while todo and len(out) < steps:
            cost, _, n, mask, data = heapq.heappop(todo)
            if cost > FAR:
                break
            if not mask & ~seen.get((n, data), 0):
                continue
            seen[n, data] = seen.get((n, data), 0) | mask
            op, value = self.slice.op(n), cpu.values[n]
            operands = self.slice.operands(n, mask)
            values = [o for o in operands if o[2] == 'value']
            address = next((o for o in operands if o[2] == 'address'), None)
            condition = None
            if op[0] in BRANCH or op[0] == 'jalr':
                add('chosen', n)
            elif op[0] in LOAD and len(cpu.deps[n]) == 1:
                add('read', n, value)
            elif op[0] in LOAD:
                if any(o[2] == 'first' for o in operands):
                    self.first(n, value, add)
                for d, m in self.index(address[0]):
                    heapq.heappush(todo, (cost + 2, -d, d, m, False))
            elif op[0] in STORE:
                if not self.local(n):
                    place = self.place(n)
                    if place and place[3]:
                        add('stored', n, value)
                        condition = self.slice.decides(n)
            elif self.slice.copies(n, mask, operands) or self.moved(n, operands):
                pass
            elif values:
                add('made', n, value)
                cost += 1
                condition = self.slice.decides(n)
            else:
                add('constant', n, value)
                condition = self.slice.decides(n)
            for branch in [condition, *(self.slice.skipped(n) if op[0] not in BRANCH else ())]:
                if branch is not None and self.own((self.image.line(cpu.pcs[branch]) or ('',))[0]):
                    heapq.heappush(todo, (cost + 2, -branch, branch, M, False))
            for d, m, _ in values:
                if d != START:
                    heapq.heappush(todo, (cost, -d, d, m, data))
        self.cut = len(out) >= steps and bool(todo)     # there was more to say
        return out

    def moved(self, n, operands):
        """The way to the pins puts bytes together into words and takes them apart. Nobody computed there."""
        line = self.image.line(self.cpu.pcs[n])
        return (not line or not self.own(line[0])) and self.slice.op(n)[0] in (
            'slli', 'srli', 'srai', 'or', 'ori', 'and', 'andi', 'xor', 'xori') and any(o[2] == 'value' and o[0] != START for o in operands)

    def local(self, n):
        """A store into the function's own part of the stack: a variable that is gone with the call."""
        address, frame = self.cpu.where[n], self.cpu.frames[n]
        return self.image.symbols.get('__bss_end', 0) <= address < (frame.sp or 1 << 32)

    def first(self, n, value, add):
        """A load of something that no instruction wrote: a table, or a variable's first value."""
        address = self.cpu.where[n]
        variable = self.image.variable(address)
        if variable:
            name, file, line, offset = variable
            if self.own(file):
                add('table' if self.image.is_constant(address) else 'start', n, value,
                    name + (', byte %d' % offset if offset else ''), (file, line, name))
                return
        add('constant', n, value)

    def index(self, n):
        """Which row of a table, or which element: what was added to the place where the table begins.
        A plain pointer, or a field at a fixed distance from it, has none."""
        out, todo = [], [n]
        while todo:
            n = todo.pop()
            if n == START or self.slice.op(n)[0] not in ('add', 'addi'):
                continue
            values = [d for d, _, role in self.slice.operands(n, M) if role == 'value' and d != START]
            far = [d for d in values if self.cpu.values[d] >= self.data]
            todo += far
            if self.slice.op(n)[0] == 'add' and len(far) == 1 and len(values) == 2:
                out += [(d, M) for d in values if d not in far]
        return out


def load(path):
    if path.endswith('.json'):
        found = json.load(open(path))
        if isinstance(found, dict):         # listen/record.py
            return wire.Clocked(found['bytes']) if found['bus'] == 'spi' else wire.Serial(found['bytes'], found['bit'])
        return [tuple(row) for row in found]
    return wire.from_file(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('elf')
    parser.add_argument('recording')
    parser.add_argument('byte', type=int, nargs='?', help='which data byte, from 1, as GDB counts them')
    parser.add_argument('--register', action='store_true', help='not the byte, but the register number it went to')
    parser.add_argument('--right', type=lambda s: int(s, 0), help='what the byte should have been')
    o = parser.parse_args()
    run = Rewind(o.elf, load(o.recording))
    rows = run.bytes()
    if run.problem:
        print('I do not know: %s.' % run.problem)
        return 1
    if o.byte is None:
        print('The second run sent the same: %d data bytes, %d instructions.' % (len(rows), len(run.cpu.pcs)))
        for n, (_, kind, device, register, index, value) in enumerate(rows, 1):
            if device is None:
                print('%4d  write 0x%02X' % (n, value))
                continue
            print('%4d  %-5s device 0x%02X register %s byte %d: 0x%02X' % (
                n, 'write' if kind == 'W' else 'read', device, '--' if register is None else '0x%02X' % register, index, value))
        return 0
    if not 1 <= o.byte <= len(rows):
        parser.error('the recording has the data bytes 1 to %d' % len(rows))
    try:
        k = rows[o.byte - 1][0]
        for step in run.chain(run.pointer(k) if o.register else k, o.right):
            print(step)
    except Unknown as reason:
        print('I do not know: %s.' % reason)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
