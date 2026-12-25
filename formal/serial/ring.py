#!/usr/bin/env python3
"""The sending engine of uart_break and the ring of 64 bytes: every state.

    python3 formal/serial/ring.py            half a minute
    python3 formal/serial/ring.py --long     more random runs of the golden model

The search (ring.cpp) runs the words of the program tick by tick, with free choices for
everything outside: see there. The checks below join it to receiver.py and to the golden
model. README.md in this folder has the argument as a whole.
"""
import argparse
import os
import random
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'formal', 'breakpoints'), HERE]

import liveness  # noqa: E402
from chameleon import asm, isa, serialbreak  # noqa: E402
from chameleon.model import RUNNING, Engine, Model  # noqa: E402

CURRENT = os.path.join(ROOT, 'programs', 'uart_break', 'uart_break.cham')
OLD = {c: os.path.join(HERE, 'old', 'before_%s.cham' % c) for c in ('135dcd7', 'd65613f')}
NEVER_CLOSER = 290                      # ticks between two bytes in the ring: receiver.py lets a sender be
                                        # 3.75% fast, 308 ticks, and `head` counts within 4 ticks
BAUD = 468_750                          # the sending engine then runs a tick each slot
# The data words, and the bits of them that the search keeps. It never needs the others.
DATA = {'head': 0xFFFFFFFF, 'tail': 0xFFFFFFFF, 'hold': 0xFFFFFFFF, 'prev': 0, 'key': 0}


def build(folder):
    out = os.path.join(folder, 'ring')
    subprocess.run(['g++', '-O3', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-o', out,
                    os.path.join(HERE, 'ring.cpp')], check=True)
    return out


def assemble(source):
    with open(source, encoding='utf-8') as f:
        return asm.assemble(f.read())[0]


class Case:
    def __init__(self, source=CURRENT):
        self.program = p = assemble(source)
        labels = p.labels
        words = dict(enumerate(p.words, p.base))
        wrong = [a for a, w in words.items() if a < labels['head'] and isa.decode(w)['illegal']]
        if wrong:                           # the chip stops at one, and ring.cpp does not know that
            raise ValueError('an illegal instruction at %s' % wrong)
        data = [labels[n] for n in DATA]
        dead = liveness.dead(words, labels['tx'], data)
        names = {n: b for n, b in liveness.BITS.items()} | {a: 256 << k for k, a in enumerate(data)}
        lines = ['%s %x' % (n, labels[n]) for n in ('head', 'tail', 'hold', 'slot0', 'ready', 'hit', 'ring')]
        lines.append('entry %x' % labels['tx'])
        lines += ['word %x %x' % w for w in sorted(words.items())]
        lines += ['data %x %x' % (labels[n], keep) for n, keep in DATA.items()]
        lines += ['dead %x %x' % (a, sum(names.get(n, 0) for n in d)) for a, d in dead.items()]
        self.text = '\n'.join(lines) + '\n'
        self.code = {a for a in dead if not labels['slot0'] < a < labels['ready']}

    def run(self, ring, **options):
        with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f:
            f.write(self.text)
        t = time.time()
        r = subprocess.run([ring, f.name] + ['%s=%s' % o for o in options.items()], capture_output=True, text=True)
        os.unlink(f.name)
        if r.returncode:
            raise RuntimeError(r.stderr or 'ring ended with %d' % r.returncode)
        out = {n: int(v) if v.isdigit() else v for n, _, v in (s.partition(' ') for s in r.stdout.splitlines())}
        return dict(out, time=time.time() - t)

    def empty(self, r):
        """Instructions that the search never reached."""
        return sorted(self.code - {int(a, 16) for a in r['ran'].split()})


# ------------------------------------------------------------ the pointers
class Alone:
    """The sending engine alone on a memory, a tick for each slot."""

    def __init__(self, program):
        self.lanes, self.flags, self.cycle, self.irqs = [], 0, 0, []
        self.trace, self.fetched = {}, [0]
        self.mem = [0] * 1024
        self.mem[program.base:program.base + len(program.words)] = program.words
        self.engine = e = Engine(self, 0)
        e.cfg.apply_program(program)
        e.cfg.update(entry=program.labels['tx'], div=0x100, in_base=0, in_right=1, out_base=0, out_right=1)
        e._load_reset_state()
        e.status = RUNNING

    def slot(self, sample):
        e, self.trace = self.engine, {}
        self.fetched[0] = self.mem[e.pc]
        e.slot(sample, 0)
        assert e.status == RUNNING
        if e.mem_req:
            kind, a, v = e.mem_req
            e.mem_req = None
            if kind == 'ld':
                e.mem_word = self.mem[a]
            else:
                self.mem[a] = v


def rotation(source=CURRENT):
    """ring.cpp counts the places from `tail`. For all 64 places and all 64 distances the
    program does the same: from `next`, with a free line and a stop at no byte, the same
    addresses for a whole byte, the byte of the place at `tail` on the line, and `tail`
    one place on. Also: what the slots see is the word `prev` and the byte, and the byte
    goes to `prev` for the next one. None if so."""
    p = assemble(source)
    labels, first, rng = p.labels, {}, random.Random(1)
    for place in range(64):
        for waiting in range(64):
            chip = Alone(p)
            data = [rng.randrange(256) for _ in range(64)]
            chip.mem[labels['ring']:labels['ring'] + 64] = data
            chip.mem[labels['head']], chip.mem[labels['tail']] = (place + waiting) & 63, place
            before = rng.randrange(256)
            chip.mem[labels['prev']] = before << 8
            chip.engine.out, chip.engine.pc = 1, labels['next']
            path, start = [], None
            for n in range(400):
                if chip.engine.pc == labels['slot0'] and not chip.engine.delay_left and waiting and chip.mem[labels['tail']] == place:
                    if chip.engine.x != before << 8 | data[place]:
                        return 'the slots do not see the two bytes at place %d' % place
                chip.slot(0)
                path.append((chip.engine.pc, chip.engine.out & (3 if start is None else 2)))
                if start is None and not chip.engine.out & 1:
                    start = n
                if start is not None and n < start + 288 and n >= start + 32:
                    if (chip.engine.out & 1) != data[place] >> (n - start) // 32 - 1 & 1:
                        return 'place %d, %d waiting: another byte on the line' % (place, waiting)
                if start is not None and n == start + 288 and chip.mem[labels['prev']] != data[place] << 8:
                    return 'the byte at place %d is not kept as the byte before the next one' % place
            if (start is None) != (not waiting) or path != first.setdefault(waiting, path):
                return 'place %d, %d waiting: another way through the program' % (place, waiting)
            if start is not None and waiting == 1 and chip.mem[labels['tail']] != (place + 1) & 63:
                return '`tail` does not move on from place %d' % place
    # The same with a stop at the first byte, and a receiver that is not ready before it
    # and after it: at all places the same addresses, one stop, and the host sees
    # the two bytes in `key`.
    base, words = serialbreak.every_byte(p, 0)
    for waiting in (1, 2, 40, 63):
        for place in range(64):
            chip = Alone(p)
            chip.mem[base:base + len(words)] = words
            chip.mem[labels['head']], chip.mem[labels['tail']] = (place + waiting) & 63, place
            chip.mem[labels['prev']], chip.mem[labels['ring'] + place] = 0xA500, place + 100
            chip.engine.out, chip.engine.pc = 1, labels['next']
            path, stops = [], 0
            for n in range(700):
                if n == 200:
                    if chip.mem[labels['key']] != 0xA500 | place + 100:
                        return 'at a stop the host does not see the two bytes in `key`'
                    chip.mem[labels['hold']] = 0
                before = chip.engine.pc
                chip.slot(int(n < 300))
                stops += before != labels['hit'] == chip.engine.pc and chip.mem[labels['tail']] == place
                path.append((chip.engine.pc, chip.engine.out & 2))
            if stops != 1 or path != first.setdefault((waiting, 'stop'), path):
                return 'place %d, %d waiting: %d stops at one byte' % (place, waiting, stops)
    return None


# ------------------------------------------------------------ the golden model
class Sender:
    """8N1 at `bit` clocks a bit. It may start `after_stop` more bytes after "stop"."""

    def __init__(self, rng, count, bit, after_stop, pauses=True):
        self.rng, self.left, self.bit, self.after_stop, self.pauses = rng, count, bit, after_stop, pauses
        self.sent, self.began, self.free, self.credit, self.flow = [], None, 200.0, None, 0

    def level(self, c, flow):
        if flow and not self.flow:
            self.credit = self.after_stop
        self.flow = flow
        if self.began is not None and c - self.began >= 10 * self.bit:
            self.free, self.began = self.began + 10 * self.bit, None
            if self.pauses and self.rng.random() < 0.1:
                self.free += self.rng.randrange(6000)
        if self.began is None and self.left and c >= self.free and (not flow or self.credit):
            self.credit = self.credit - 1 if flow else None
            self.began, self.left = max(self.free, c - 1.0), self.left - 1
            self.sent.append(self.rng.randrange(4) if self.rng.random() < 0.8 else self.rng.randrange(256))
        if self.began is None:
            return 1
        k = int((c - self.began) // self.bit)
        return 0 if k == 0 else self.sent[-1] >> k - 1 & 1 if k < 9 else 1


class Watcher:
    """The receiver: looks in the middle of each bit of 128 clocks."""

    def __init__(self):
        self.got, self.began, self.bits = [], None, []

    def look(self, c, level):
        if self.began is None:
            if not level:
                self.began, self.bits = c, []
        elif c - self.began == 128 * (len(self.bits) + 1) + 64:
            self.bits.append(level)
            if len(self.bits) == 9:
                self.got.append(sum(b << k for k, b in enumerate(self.bits[:8])) if level else -1)
                self.began = None


def chip(source=CURRENT):
    """(golden model with both engines of the program, program)."""
    p, m = assemble(source), Model()
    m.load_program(0, p)
    for k, cfg in enumerate(serialbreak.configs(p, BAUD)):
        for a, w in enumerate(cfg):
            m.write_cfg_word(k, a, w)
    m.pad_in[0], m._in_hist[0] = 1, [1] * m.IN_LATENCY
    return m, p


def golden(seed, count, source=CURRENT, fast=0.0):
    """Both engines on the golden model with a sender, a receiver and a host that act at
    random, and real breakpoints. Returns (bytes sent, bytes received, stops, the most
    bytes waiting, a line for ring.cpp for each tick of the sending engine)."""
    rng = random.Random(seed)
    m, p = chip(source)
    for slot in range(4):
        base, words = rng.choice([
            lambda: serialbreak.empty(p, slot), lambda: serialbreak.value(p, slot, rng.randrange(4)),
            lambda: serialbreak.pair(p, slot, rng.randrange(4), rng.randrange(4)),
            lambda: serialbreak.every_byte(p, slot)])()
        for a, w in enumerate(words, base):
            m.mem[a] = w
    m.start(0)
    m.start(1)
    sender, watcher = Sender(rng, count, 128 * (1 - fast), 16), Watcher()
    head, tail, hold = (p.labels[n] for n in ('head', 'tail', 'hold'))
    lines, stops, most, ready, release, row = [], 0, 0, 0, None, None
    while len(watcher.got) < count and m.cycle < 128 * 10 * 40 * count:
        c, e = m.cycle, m.engines[1]
        out = m.pad_out(1)[0] if c > 40 else 1
        watcher.look(c, out & 1)
        if rng.random() < 1 / 3000:
            ready = int(rng.random() < 0.4)
        m.pad_in[0], m.pad_in[1] = sender.level(c, out >> 1 & 1), ready
        # The engine sees what the pin was IN_LATENCY clocks before its slot, 4n + 1.
        if c & 3 == 1:
            row = [m._in_hist[1][0] & 1]
        m.step()
        if c & 3 == 1:
            row += [e.pc, e.delay_left, int(e.stalled), e.out & 3]
        elif c & 3 == 2 and row:
            row.append(m.mem[head])
        elif c & 3 == 3 and row:
            if e.ticks:
                lines.append(' '.join(map(str, row + [m.mem[tail]])))
            if m.mem[hold] and release is None:
                stops += 1
                release = c + (rng.randrange(60_000) if rng.random() < 0.2 else rng.randrange(20, 2000))
            elif release is not None and c >= release:
                m.mem[hold], release = 0, None
        most = max(most, (m.mem[head] - m.mem[tail]) % 64)
    return sender.sent, watcher.got, stops, most, lines


def after_stop(extra, fast=0.037):
    """A long stop, a sender that is as fast as it may be and starts `extra` bytes after
    "stop". Do all bytes come out?"""
    m, p = chip()
    base, words = serialbreak.value(p, 0, 0)
    for a, w in enumerate(words, base):
        m.mem[a] = w
    m.start(0)
    m.start(1)
    count = 100
    sender, watcher = Sender(random.Random(1), count, 128 * (1 - fast), extra, pauses=False), Watcher()
    sender.rng.randrange = lambda n, count=[0]: count.__setitem__(0, count[0] + 1) or (count[0] > 1) * (count[0] % 255 + 1) & 255
    sender.rng.random = lambda: 1.0
    while m.cycle < 1280 * 250:
        c = m.cycle
        out = m.pad_out(1)[0] if c > 40 else 1
        watcher.look(c, out & 1)
        m.pad_in[0] = sender.level(c, out >> 1 & 1)
        m.step()
        if c == 1280 * 90:
            m.mem[p.labels['hold']] = 0
    return watcher.got == sender.sent


def follow(ring, seed, bytes_sent=150):
    """Every tick of a random run of the golden model is a step of the search."""
    sent, got, stops, most, lines = golden(seed, bytes_sent, fast=(seed % 3) * 0.015)
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f:
        f.write('\n'.join(lines) + '\n')
    r = Case().run(ring, follow=f.name)
    os.unlink(f.name)
    wrong = r.get('why') or (None if sent == got else 'other bytes come out')
    return wrong, len(lines), stops, most


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--long', action='store_true', help='60 random runs of the golden model')
    args = ap.parse_args()
    good = True

    def report(ok, text):
        nonlocal good
        good = good and bool(ok)
        print(('ok    ' if ok else 'FAIL  ') + text, flush=True)
    with tempfile.TemporaryDirectory() as folder, ProcessPoolExecutor() as pool:
        ring = build(folder)
        turned = pool.submit(rotation)
        extra = {n: pool.submit(after_stop, n) for n in (18, 19)}
        runs = [pool.submit(follow, ring, seed) for seed in range(60 if args.long else 8)]
        case = Case()
        r = case.run(ring)
        report(r['result'] == 'proved' and not case.empty(r) and r['apart'] < NEVER_CLOSER,
               '%s, %d states. No byte is lost, added or sent early, and at most %s wait' % (r['result'], r['states'], r['waiting']))
        print('      a byte that nothing holds starts within %(no_start)s ticks, "go" comes within %(no_go)s ticks of room for 20 bytes,\n'
              '      the last look at the breakpoints is at most %(after_compare)s ticks before a start bit, and at the receiver %(after_ready)s.\n'
              '      32 ticks are a bit. Two looks at `head` are at most %(apart)s ticks apart' % r)
        r = case.run(ring, after_stop=17)
        report(r['result'] == 'broken' and r['why'] == 'the ring overflows',
               'with 17 bytes after "stop" the search finds: %s' % r.get('why'))
        for commit, path in OLD.items():
            r = Case(path).run(ring)
            report(r['result'] == 'broken', 'the program before %s: %s' % (commit, r.get('why')))
        report(turned.result() is None, 'at all 64 places of the ring the program does the same: %s' % (turned.result() or 'yes'))
        found = [j.result() for j in runs]
        wrong = [w for w, *_ in found if w]
        report(not wrong and sum(f[2] for f in found), 'every tick of %d random runs of the golden model is a step of the search, '
               '%d ticks, %d stops, up to %d bytes waiting: %s'
               % (len(found), sum(f[1] for f in found), sum(f[2] for f in found), max(f[3] for f in found), wrong or 'yes'))
        report(extra[18].result() and not extra[19].result(),
               'golden model, a sender 3.7 %% fast and a long stop: 18 bytes after "stop" come through %s, 19 %s'
               % (extra[18].result(), extra[19].result()))
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
