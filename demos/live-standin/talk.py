"""The bench: a sensor that loses its power at random times and gets it back.

    python3 talk.py try [TRANSFERS] [SEED]      a controller made by this file, for a quick look
    linux.py is the same bench with Linux as the controller
"""

import os
import pathlib
import random
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'breakpoints'), str(HERE.parent / 'live-repair')]
import bench                            # noqa: E402
import repair                           # noqa: E402
import standin                          # noqa: E402

SENSOR, TEMPERATURE, LIMIT = 0x48, 0, 3
FREE = 400
TRANSFER = 70_000                       # clocks, about


class Bus(bench.Bus):
    def __init__(self, harness, wave, seed, fix=True):
        super().__init__(harness, wave)
        repair.quiet(self)
        if fix:
            standin.install(self, SENSOR, FREE)
        self.random = random.Random('stand-in %s' % seed)
        self.dead, self.last, self.deaths = False, [], 0
        self.readings = []              # [what the sensor has, what the chip has kept, was it dead, did that change]
        self.writes = []                # [was it dead, did that change]
        self.before = []                # for each reading: how many writes came before it
        self.next()

    def write(self, address, words):
        assert not hasattr(self, 'readings'), 'the host is not needed any more'
        super().write(address, words)

    def read(self, address, count=1):
        assert not hasattr(self, 'readings'), 'the host is not needed any more'
        return super().read(address, count)

    def next(self):                     # each time for 1 to 20 transfers
        self.due = self.clock + self.random.randrange(TRANSFER, 20 * TRANSFER)

    def drain(self):
        pass

    def check(self):
        if self.clock >= self.due:
            self.call('i %d' % self.random.randint(1, 2000))
            self.dead = not self.dead
            self.deaths += self.dead
            self.call('k %d' % self.dead)
            self.heat()
            self.next()

    def heat(self):
        self.call('t %d' % (self.half // 2 * 1000 + self.half % 2 * 500))

    half = 42

    def transfer(self, address, messages, done):
        reading = address == SENSOR and len(messages) == 2 and messages[0] == (False, bytes([TEMPERATURE]))
        if reading:
            self.half = self.random.randrange(128)          # half degrees from 0 to 63.5
            self.heat()
        before, half = (self.dead, self.deaths), self.half

        def finished(ok, got):
            died, back = self.deaths != before[1], before[0]
            change = 'died' if died else 'back' if back and not self.dead else ''
            if address == SENSOR and len(messages) == 1:
                self.writes.append([back, change])
            if reading:
                self.before.append(len(self.writes))
                self.readings.append([half * 500, self.last, back, change])
                if not died and ok and got == bytes([half // 2, half % 2 * 0x80]):       # it passed whole
                    self.last = [*self.last[-1:], half * 500]
            done(ok, got)
        super().transfer(address, messages, finished)


def verdict(value, reading):
    """right: the sensor's own value. kept: one of the last two that passed whole before it died.
    cut: it died in this transfer."""
    true, last, dead, change = reading
    if change == 'died':
        return 'cut' if value is not None else 'cut, an error'
    if value is None:
        return 'an error'
    if not dead or change == 'back' and value == true:
        return 'right' if value == true else 'wrong'
    if len(last) < 2:
        return 'nothing to keep'            # dead before the second reading
    return 'kept' if value in last else 'wrong'


def written(ok, write):
    dead, change = write
    if change == 'died':
        return 'cut' if ok else 'cut, an error'
    return ('kept' if dead and not change else 'right') if ok else 'an error'


def harness():
    found = [HERE.parent / d / 'obj/Vtt_um_vignesh_nagarajan_vn_chameleon' for d in ('live-standin/build/linux', 'live-standin/build')]
    return str(next(p for p in found if p.exists()))


def once(bus, messages):
    got = []
    bus.transfer(SENSOR, messages, lambda ok, data: got.append(data if ok else None))
    command, bus.active = bus.queue.pop(0)
    bus.call(command)
    while bus.busy:
        bus.call('i 2000')
        bus.check()
    done, bus.active = bus.active, None
    answer = bus.call('r')
    done(answer != 'nak', bytes.fromhex(answer[3:]))
    bus.call('i 3000')
    return got[0]


def attempt(transfers=100, seed=1):
    for fix in True, False:
        bus, r, said = Bus(harness(), '/dev/null', seed, fix), random.Random(seed), {}
        for _ in range(transfers):
            if r.random() < .5:
                got = once(bus, [(False, bytes([LIMIT, r.randrange(128), 0]))])
                word = 'write ' + written(got is not None, bus.writes[-1])
            else:
                got = once(bus, [(False, bytes([TEMPERATURE])), (True, 2)])
                word = 'read ' + verdict(got and got[0] * 1000 + (got[1] >> 7) * 500, bus.readings[-1])
            said[word] = said.get(word, 0) + 1
        bus.sim.kill()
        print('%-20s the sensor died %d times. %s' % ('With the stand-in:' if fix else 'Without:', bus.deaths, ', '.join('%s %d' % p for p in sorted(said.items()))))


if __name__ == '__main__':
    bench.log = lambda text: None
    if sys.argv[1:2] == ['try']:
        attempt(*map(int, sys.argv[2:]))
