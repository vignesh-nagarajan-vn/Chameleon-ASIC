"""One run on the simulated chip: a driver reads its device, and the chip in the
middle of the bus changes one byte that the device sends.

    python3 runs.py DRIVER                 what the driver reads without a change
    python3 runs.py DRIVER K VALUE [always]

K counts the bytes that the device sends, from 0. The breakpoint is on the place
of byte K (register and index). It lets the visits before pass and changes this
one, and with `always` also all later ones."""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'breakpoints'))

import bench                                # noqa: E402  demos/breakpoints/bench.py

B = os.environ.get('B', os.path.join(HERE, 'build'))
CROSS = os.environ.get('CROSS', 'riscv64-unknown-elf-')
bench.log = lambda text: None               # thousands of runs
ROUNDS, VALUES = 3, 13                      # app.h
WORDS = 9 + ROUNDS * (1 + 3 * VALUES)
SLACK = 1024                                # bytes of stack that a run may use on top
FILL = 'a5a5a5a5'                           # harness.cpp
bench.LINEAR = set()                        # no device here counts like a 24C02


def signed(word):
    return word - (word >> 31 << 32)


class Program:
    """What the bench has to know of a build."""

    def __init__(self, name):
        self.name, self.device = name, name.split('-')[0]
        self.binary = os.path.join(B, name + '.bin')
        elf = os.path.join(B, name + '.elf')
        symbols = subprocess.run([CROSS + 'nm', elf], capture_output=True, text=True, check=True).stdout
        self.at = {s: int(a, 16) for a, _, s in (line.split() for line in symbols.splitlines())}
        with open(self.binary, 'rb') as f:
            self.image = f.read(self.at['__data_start'])    # code and constants


class Run(bench.Bus):
    def __init__(self, program):
        os.environ['DEVICE'] = program.device       # for the harness
        super().__init__(os.path.join(B, 'obj', 'Vw2c_top'), '-', '0')
        self.of = program
        self.stub.frozen = lambda: None         # no GDB: `go` lets the bus go on
        self.result, self.order = None, []      # every byte that the device sent
        self.first = 0

    def add(self, byte):
        if byte.read:
            self.order.append((byte.address, byte.value))

    def peek(self, address, count):
        text = self.call('p %x %d' % (address, count))
        return [text[i:i + 8] for i in range(0, len(text), 8)]

    def close(self):
        self.sim.stdin.close()
        self.sim.wait()

    def go(self, limit, place=None, visit=0, value=None, always=False):
        """Run to the end or to `limit` clocks. Returns how it ended."""
        self.history.add = self.add
        if place is not None:
            assert self.set_watches([(place, True)])
        self.call('l ' + self.of.binary)
        start, seen, changed = self.clock, 0, 0
        while self.clock < start + limit:
            self.call('j 4000')
            self.drain()
            self.check()
            if self.pending:
                assert self.pending.address == place and self.pending.read
                if seen == visit or seen > visit and always:
                    assert self.change(place, bytes([value]))
                    changed += 1
                seen += 1
                self.release()
                if seen > visit and not always:
                    self.set_watches([])
            done, stage = self.peek(self.of.at['result'], 2)
            if int(stage, 16) >= 2 and not self.first:
                self.first = len(self.order)    # up to here: the start and the first reading
            if done == '00000001':
                break
        self.call('i 4000')
        self.drain()
        self.clocks = self.clock - start
        self.changed = changed
        self.settings = self.call('d')
        self.result = [signed(int(w, 16)) for w in self.peek(self.of.at['result'], WORDS)]
        return 'done' if self.result[0] == 1 else 'hangs'

    def used(self):
        """Bytes of stack that this run has touched."""
        end = self.of.at['__bss_end']
        words = self.peek(end, (self.of.at['__stack_top'] - end) // 4)
        first = next(i for i, w in enumerate(words) if w != FILL)
        return 4 * (len(words) - first)

    def damage(self, stack):
        """Writes to the program itself, or between its variables and its stack."""
        code = self.peek(0, len(self.of.image) // 4)
        image = [self.of.image[i:i + 4][::-1].hex() for i in range(0, len(code) * 4, 4)]
        return code != image or self.used() > stack + SLACK


def clean_run(name):
    run = Run(Program(name))
    end = run.go(40_000_000)
    found = dict(end=end, clocks=run.clocks, order=run.order, first=run.first, stack=run.used(), settings=run.settings,
                 result=run.result)
    found['bytes'] = len(run.order)
    run.close()
    return found


def changed_run(name, base, k, value, always=False):
    """Byte `k` becomes `value`. `base` is from clean_run."""
    place = base['order'][k][0]
    visit = sum(p == place for p, _ in base['order'][:k])
    run = Run(Program(name))
    end = run.go(4 * base['clocks'] + 400_000, place, visit, value, always)
    if end == 'done' and run.damage(base['stack']):
        end = 'outside'
    bytes_sent, result, changed = len(run.order), run.result, run.changed
    # The chip's own record of the byte: it passed on what the host put there
    assert changed and run.order[k] == (place, value), (name, k, value, run.order[k])
    run.close()
    return dict(k=k, value=value, always=int(always), end=end, sent=bytes_sent, settings=run.settings,
                clocks=run.clocks, result=result)


if __name__ == '__main__':
    name, rest = sys.argv[1], sys.argv[2:]
    base = clean_run(name)
    if rest:
        print(json.dumps(changed_run(name, base, int(rest[0]), int(rest[1], 0), 'always' in rest)))
    else:
        print(json.dumps(base))
