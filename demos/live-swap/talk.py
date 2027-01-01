"""The bench: a bus that is in use all the time, and an engine that gets another program again and again.

    python3 talk.py try [SWAPS] [SEED]                  a controller made by this file, for a quick look
    python3 talk.py reload [TRIALS] [SEED]              the control: the new program is simply started
    linux.py is the same bench with Linux as the controller

Two programs take turns. Both are programs/i2c_break, at different places in the memory. The
second one also has the repair of ../live-repair: it clears bit 6 of the temperature. The sensor
lies by this bit, so each reading tells which program has carried it.
"""

import collections
import json
import os
import pathlib
import random
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'breakpoints'), str(HERE.parent / 'live-repair')]
import bench                            # noqa: E402
import repair                           # noqa: E402
import swap                             # noqa: E402
from chameleon import asm, host         # noqa: E402

SENSOR, TEMPERATURE, LIMIT, STUCK = 0x48, 0, 3, 0x40
SOURCE = os.path.join(bench.ROOT, 'programs/i2c_break/i2c_break.cham')
FIRST, SECOND = 0, 400                          # where the two programs are
PARK, RESUME, FIX = 300, 330, 660               # free words
TRANSFER = 70_000                               # clocks, about


class Bus(bench.Bus):
    def __init__(self, harness, wave, seed, kind='swap', most=10 ** 9):
        super().__init__(harness, wave)
        self.programs = [asm.assemble_file(SOURCE, base)[0] for base in (FIRST, SECOND)]
        for program in self.programs[::-1]:
            self.program = program
            if program.base:
                self.write(program.base, program.words)
            repair.quiet(self)
            for slot in range(4):
                self.arm(slot)
        for address, words in repair.words(self.programs[1], 0, (SENSOR, TEMPERATURE, True, 0), repair.bits(0xFF & ~STUCK, 0), base=FIX):
            self.write(address, words)
        for program in self.programs:           # as they are in the memory now
            program.words = [w for n in range(0, len(program.words), 64) for w in self.read(program.base + n, min(64, len(program.words) - n))]
        self.random, self.kind, self.most = random.Random('live swap %s' % seed), kind, most
        self.now, self.swap, self.due = 0, None, 0
        self.places, self.held, self.readings = collections.Counter(), [], []
        self.next()

    def next(self):
        self.due = self.clock + self.random.randrange(2 * TRANSFER)

    def drain(self):
        pass

    def check(self):
        """Called every 2,000 clocks or so. A swap may begin at any clock of them."""
        if self.swap:
            if self.irq:
                place = self.swap.finish()
                self.held.append(self.clock - self.begun)
                self.places[place] += 1
                self.now, self.swap = 1 - self.now, None
                self.next()
        elif self.clock >= self.due and len(self.held) < self.most and self.active:
            self.call('i %d' % self.random.randint(1, 2000))
            old, new = self.programs[self.now], self.programs[1 - self.now]
            if self.kind == 'swap':
                self.swap, self.begun = swap.Swap(self, old, new, PARK, RESUME), self.clock
                order = list(self.swap.places)
                self.random.shuffle(order)
                self.swap.begin(order)
            else:                               # what a programmer does
                control = host.engine_addr(0, host.CONTROL)
                self.write(control, [host.CTRL_STOP])
                self.write(host.engine_addr(0, host.CFG0), [new.base])
                self.write(control, [host.CTRL_START])
                self.now = 1 - self.now
                self.held.append(0)
                self.due = 10 ** 18

    def transfer(self, address, messages, done):
        if address != SENSOR or len(messages) != 2 or messages[0] != (False, bytes([TEMPERATURE])):
            return super().transfer(address, messages, done)
        half = self.random.randrange(128)       # half degrees from 0 to 63.5
        self.call('t %d' % ((half // 2 | STUCK) * 1000 + half % 2 * 500))
        before = self.now, bool(self.swap), len(self.held)

        def finished(ok, got):
            same = len(self.held) == before[2] and not before[1] and not self.swap
            self.readings.append([half * 500, self.now if same else None])
            done(ok, got)
        super().transfer(address, messages, finished)


def harness():
    found = [HERE.parent / d / 'obj/Vtt_um_vignesh_nagarajan_vn_chameleon' for d in ('live-swap/build/linux', 'live-repair/build/linux', 'breakpoints/build')]
    return str(next(p for p in found if p.exists()))


def once(bus, messages, limit=1_000_000):
    """One transfer: the bytes read, None if the device did not answer, or 'stuck'."""
    got, end = [], bus.clock + limit
    bus.transfer(SENSOR, messages, lambda ok, data: got.append(data if ok else None))
    command, bus.active = bus.queue.pop(0)
    bus.call(command)
    while bus.busy or bus.swap and bus.irq:
        bus.call('i 2000')
        bus.check()
        if bus.clock > end:
            return 'stuck'
    done, bus.active = bus.active, None
    answer = bus.call('r')
    done(answer != 'nak', bytes.fromhex(answer[3:]))
    bus.call('i 3000')
    return got[0]


def right(bus, r):
    """One transfer of a made-up controller: write a limit and read it, or read the temperature."""
    if r.random() < .5:
        limit = bytes([r.randrange(128), r.choice([0, 0x80])])
        written = once(bus, [(False, bytes([LIMIT]) + limit)])
        if written is None or written == 'stuck':
            return False
        return once(bus, [(False, bytes([LIMIT])), (True, 2)]) == limit
    got = once(bus, [(False, bytes([TEMPERATURE])), (True, 2)])
    if got is None or got == 'stuck':
        return False
    value, (true, program) = (got[0] * 1000 + (got[1] >> 7) * 500), bus.readings[-1]
    return value in ({0: [true + 64000], 1: [true], None: [true, true + 64000]}[program])


def attempt(swaps=100, seed=1):
    bus, r, transfers, wrong = Bus(harness(), '/dev/null', seed, most=swaps), random.Random(seed), 0, 0
    while len(bus.held) < swaps or bus.swap:
        transfers, wrong = transfers + 1, wrong + (not right(bus, r))
    print('%d swaps in %d transfers, %d wrong. SCL was held for at most %d clocks' % (len(bus.held), transfers, wrong, max(bus.held)))
    show(bus.places.items())
    return not wrong


def show(places):
    """How often the engine was at each place: a byte's bit 7 comes first."""
    found = dict(places)
    for kind in ('address', 'register', 'data', 'data to the controller'):
        print('  %-24s bits 7 to 0: %s' % (kind, ' '.join(str(found.get((kind, bit), 0)) for bit in range(7, -1, -1))))
    for kind in ('ACK', 'ACK of the controller'):
        print('  %-24s %d' % (kind, found.get((kind, None), 0)))


def reload(trials=50, seed=1):
    bad = 0
    for k in range(trials):
        bus, r = Bus(harness(), '/dev/null', '%s %d' % (seed, k), 'reload', most=1), random.Random(k)
        bus.due = 0
        bad += not all(right(bus, r) for _ in range(2))
        bus.sim.kill()
    print('simply started: in %d of %d trials a transfer was wrong or the bus got stuck' % (bad, trials))
    (HERE / 'build').mkdir(exist_ok=True)
    (HERE / 'build/reload.json').write_text(json.dumps(dict(bad=bad, trials=trials)) + '\n')


if __name__ == '__main__':
    kind, *rest = sys.argv[1:]
    bench.log = lambda text: None
    if kind == 'try':
        sys.exit(not attempt(*map(int, rest)))
    if kind == 'reload':
        reload(*map(int, rest))
