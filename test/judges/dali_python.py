#!/usr/bin/env python3
"""python-dali as the judge of programs/dali.

    python3 test/judges/dali_python.py

python-dali has the other half of the bus in software: `Commissioning`, the
search that gives each control gear a short address, and `Gear`, the control
gear of its own tests. It works on frames and has no wires, so the
Manchester code and the times on the bus are made and read here.

1. The chip is the control device. It sends what python-dali's sequences ask
   for, and two of python-dali's gears share the open-drain bus with it.
2. The chip is a control gear, with one of python-dali's gears as its host
   software. The other gear and the control device are software.

The same sequence also runs inside python-dali alone. Each command and each
answer must be the same. Two gears that say yes at once overlap on the wire.
python-dali takes an invalid answer as a yes too. The script counts how many of
them are invalid on the wire; see FV-53 in docs/second-judges.md. The search
runs 32 times faster than
the standard's 1200 bit/s, because it needs hundreds of frames. Groups and
levels run at the real rate. Controls: one changed number in each program.
SEED picks other addresses.
"""

import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'realrate'))
from board import Board, bidir, build, rng, ROOT  # noqa: E402

from importlib.metadata import version  # noqa: E402
from dali import sequences  # noqa: E402
from dali.address import GearShort  # noqa: E402
from dali.command import Command  # noqa: E402
from dali.frame import BackwardFrame, BackwardFrameError, ForwardFrame  # noqa: E402
from dali.gear import general as g  # noqa: E402
from dali.tests.fakes import Bus, Gear  # noqa: E402

TE = 1e6 / 2400
BUS = bidir(0)
NO_ANSWER, INVALID, SENT = 0x100, 0x200, 0x300


def halves(value, bits):
    """Levels of the half bits after a start bit. A 1 is low, then high."""
    seq = [1] + [value >> k & 1 for k in range(bits - 1, -1, -1)]
    return [v for b in seq for v in ((0, 1) if b else (1, 0))]


def combine(answers, te):
    """[(start, value)] on one open-drain bus: pulses from the first start."""
    edges = sorted({s + k * te for s, _ in answers for k in range(19)})
    pulses = []
    for a, b in zip(edges, edges[1:]):
        level = 1
        for s, value in answers:
            k = int((a + b - 2 * s) / 2 // te)
            if 0 <= k < 18:
                level &= halves(value, 8)[k]
        if pulses and pulses[-1][0] == level:
            pulses[-1][1] += b - a
        else:
            pulses.append([level, b - a])
    return edges[0], pulses + [[1, te]] if pulses[-1][0] == 0 else pulses


def decode(edges, te, bits):
    """The frame that starts at the first falling edge, None if there is none,
    'bad' if it breaks the code or has another length."""
    fall = [t for t, v in edges[1:] if v == 0]
    if not fall:
        return None
    level = lambda t: [v for x, v in edges if x <= t][-1]  # noqa: E731
    seq = [(level(fall[0] + (k + .25) * te), level(fall[0] + (k + .75) * te))
           for k in range(2 * bits + 2)]
    one = [a for a, b in seq if a == b]
    pairs = list(zip(one[::2], one[1::2]))
    if len(one) != 2 * bits + 2 or any(a == b for a, b in pairs) or pairs[0][0]:
        return 'bad'
    if max(t for t, _ in edges) > fall[0] + (2 * bits + 2.5) * te:
        return 'bad'
    return sum(b << k for k, (_, b) in enumerate(reversed(pairs[1:])))


class Twice:
    """The host software of a gear: configuration commands count only when
    they arrive twice in a row."""

    def __init__(self, gear):
        self.gear, self.held = gear, None

    def hear(self, value):
        command = Command.from_frame(ForwardFrame(16, value))
        if command.sendtwice and self.held != value:
            self.held = value
            return None
        self.held = None
        return self.gear.send(command)


class Chip:
    """The bus. `role` is the program on the chip."""

    def __init__(self, role, gears, scale, edit=None):
        self.te, self.role, self.log = TE / scale, role, []
        self.r = rng(f'dali {role} {scale}')
        self.b = b = Board(od=[BUS])
        path = os.path.join(ROOT, 'programs', 'dali', f'dali_{role}.cham')
        if edit:
            text = open(path).read()
            assert text.count(edit[0]) == 1
            with tempfile.NamedTemporaryFile('w', suffix='.cham', delete=False) as f:
                f.write(text.replace(*edit))
            path = f.name
        b.load(0, path, self.te / 16, outs=[BUS], ins=[BUS], od=[BUS],
               out_right=False, in_right=False)
        if edit:
            os.unlink(path)
        b.start(0)
        self.gears, self.quiet = [Twice(x) for x in gears], 0
        b.wait_us(40 * self.te)

    def answers(self, end, gears, value):
        """The software gears answer 7 to 22 Te after the frame."""
        got = [(end + self.r.uniform(8, 20) * self.te, a)
               for a in [x.hear(value) for x in gears] if a is not None]
        if got:
            at, pulses = combine(got, self.te)
            self.quiet = self.b.play(BUS, pulses, at=at)

    def transfer(self, command):
        b, te = self.b, self.te
        b.wait_us(self.quiet - b.us())      # an invalid answer is reported before its end
        start = b.us()
        value = command.frame.as_integer
        if self.role == 'controller':
            b.put(0, [value << 16 | (0x8000 if command.response else 0)])
            assert b.until(BUS, 0, 80 * te), 'the chip sends nothing'
            end = b.us() + 34 * te
            b.wait_us(35 * te)
            heard = decode(b.edges(BUS, start), te, 16)
            if heard not in (None, 'bad'):
                self.answers(end, self.gears, heard)
            word = b.get(0, 1, 80 * te)[0]
            if not command.response:
                assert word == SENT, hex(word)
                return None
            return None if word == NO_ANSWER else BackwardFrameError(255) if word == INVALID \
                else BackwardFrame(word)
        pulses = []
        for v in halves(value, 16):
            if pulses and pulses[-1][0] == v:
                pulses[-1][1] += te
            else:
                pulses.append([v, te])
        end = b.play(BUS, pulses if pulses[-1][0] else pulses + [[1, te]])
        end -= 0 if pulses[-1][0] else te
        b.wait_us(end - b.us() + te)
        self.answers(end, self.gears[1:], value)
        for word in b.get(0, 1, 8 * te):
            answer = self.gears[0].hear(word)
            if answer is not None:
                b.put(0, [answer << 24])
        b.wait_us(end + 50 * te - b.us())
        got = decode(b.edges(BUS, end + te), te, 8)
        return None if got is None else BackwardFrameError(255) if got == 'bad' \
            else BackwardFrame(got)

    def send(self, command):
        for _ in range(2 if command.sendtwice else 1):
            frame = self.transfer(command)
        return command.response(frame) if command.response else None


def run(bus, sequence):
    """Bus.run_sequence of python-dali, with a list of what was said. A search
    that meets a clash each time never ends, so it stops at 500 commands."""
    log, response = [], None
    while len(log) < 500:
        try:
            item = sequence.send(response)
        except StopIteration as stop:
            return log, stop.value
        response = None
        if isinstance(item, Command):
            response = bus.send(item)
            raw = getattr(response, 'raw_value', None)
            bus.invalid = getattr(bus, 'invalid', 0) + (raw is not None and raw.error)
            log.append((str(item), str(response)))
    return log, None


def search(role, scale=32, edit=None):
    """Commissioning of two gears without addresses."""
    r = rng(f'dali search {role}')
    preload = [r.randrange(1 << 24) for _ in range(2)]
    free = r.sample(range(64), 2)
    result, invalid = [], []
    for wires in (False, True):
        gears = [Gear(random_preload=[a]) for a in preload]
        bus = Chip(role, gears, scale, edit) if wires else Bus(gears)
        try:
            log, _ = run(bus, sequences.Commissioning(list(free), readdress=True))
            result.append((log, [x.shortaddr for x in gears]))
            invalid.append(bus.invalid)
        except (AssertionError, IndexError) as error:
            result.append(([], [f'stopped: {error}']))
        finally:
            if wires:
                bus.b.close()
    return result, invalid, bus.b.us() / 1e6


def normal(role):
    """Groups and levels at 1200 bit/s."""
    r = rng(f'dali normal {role}')
    short = r.sample(range(64), 2)
    groups = [set(r.sample(range(16), 2)) for _ in short]
    level = [r.randrange(1, 255) for _ in short]

    def talk():
        got = []
        for a, group, v in zip(short, groups, level):
            yield from sequences.SetGroups(GearShort(a), group)
            got.append((yield from sequences.QueryGroups(GearShort(a))))
            yield g.DAPC(GearShort(a), v)
            got.append((yield g.QueryActualLevel(GearShort(a))).value)
        return got
    result = []
    for wires in (False, True):
        gears = [Gear(a) for a in short]
        bus = Chip(role, gears, 1) if wires else Bus(gears)
        result.append(run(bus, talk()))
        if wires:
            bus.b.close()
    want = [x for pair in zip(groups, level) for x in pair]
    return result, want, bus.b.us() / 1e6


def main():
    build()
    print('judge: python-dali', version('python-dali'))
    failed = 0

    def line(ok, text):
        nonlocal failed
        failed += not ok
        print('ok  ' if ok else 'FAIL', text)
    with ThreadPoolExecutor(4) as pool:
        searches = {x: pool.submit(search, x) for x in ('controller', 'gear')}
        normals = {x: pool.submit(normal, x) for x in ('controller', 'gear')}
        bad = {'controller': pool.submit(search, 'controller', 32, ('set y, 15', 'set y, 14')),
               'gear': pool.submit(search, 'gear', 32, ('set y, 7', 'set y, 6'))}
        for role in ('controller', 'gear'):
            (alone, wires), invalid, seconds = searches[role].result()
            line(None not in wires[1] and len(set(wires[1])) == 2 and wires == alone,
                 f'chip as {role}, search at 32 times the rate: {len(wires[0])} commands, '
                 f'addresses {wires[1]}, {invalid[0]} times two answers at once, '
                 f'{invalid[1]} of them invalid ({seconds:.2f} s)')
            (alone, wires), want, seconds = normals[role].result()
            line(wires == alone and wires[1] == want,
                 f'chip as {role}, real rate: {len(wires[0])} commands, groups and '
                 f'levels {wires[1]} ({seconds:.2f} s)')
        for role, text in (('controller', 'one bit less in a frame'),
                           ('gear', 'one bit less in an answer')):
            (alone, wires), _, _ = bad[role].result()
            line(wires != alone, f'control: {role} sends {text}: the search fails')
    print('FAIL' if failed else 'PASS', f'{failed} wrong')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
