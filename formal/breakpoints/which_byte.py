#!/usr/bin/env python3
"""Which byte does a breakpoint of programs/i2c_break stop? For every address byte,
pointer, register, index and data byte, and for every breakpoint.

prove.py shows that a stop, wherever it comes, does no harm. It leaves open which
byte the program picks. This file runs the assembled words on values that are
formulas (z3). Four breakpoints are armed, two of each kind, and all their
parameters are formulas too.

The proof is an induction over bytes. Between two bytes the bus can be in one of six
places. In each, INVARIANT says how the data words of the program relate to the
README's idea of a position, `Position`. From each place every next event runs once,
from any values that fit the invariant: the stop must come exactly when the README
says so, and the invariant must hold again.

The bus has one fixed timing here. prove.py covers the other timings.
"""

import argparse
import importlib.util
import os
import sys
import time

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, HERE)

from chameleon import asm, isa, wirebreak  # noqa: E402
import golden  # noqa: E402
import liveness  # noqa: E402

HALFBIT = 20
CURRENT = os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham')
USCL, USDA, DSCL, DSDA = range(4)
COMPARED = ('pc', 'x', 'y', 'isr', 'osr', 'z', 'c', 't')
DATA = ('halfbit', 'phase', 'addr', 'ptr', 'owner', 'reg', 'pos', 'index', 'byte', 'key')


# ---------------------------------------------------------------- formulas
# A word is an int, or a tuple of 32 bits of which some are z3 conditions. So a bit
# that does not depend on the data stays 0 or 1, and copies of one bit stay equal.
WIDTH = 32


def bit_of(x):
    x = z3.simplify(x)
    return 1 if z3.is_true(x) else 0 if z3.is_false(x) else x


def word(x):
    """A z3 term or a tuple of bits -> a word."""
    if isinstance(x, int):
        return x & 0xFFFFFFFF
    if not isinstance(x, tuple):
        x = tuple(bit_of(z3.Extract(k, k, x) == 1) for k in range(WIDTH))
    if all(isinstance(b, int) for b in x):
        return sum(b << k for k, b in enumerate(x))
    return x


def spread(x):
    return tuple(x >> k & 1 for k in range(WIDTH)) if isinstance(x, int) else x


def term(x):
    """A word as a z3 term."""
    if isinstance(x, z3.ExprRef):
        return x
    if isinstance(x, int):
        return z3.BitVecVal(x, WIDTH)
    return z3.Concat([z3.BitVecVal(b, 1) if isinstance(b, int) else z3.If(b, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1))
                      for b in reversed(x)])


def no(b):
    return 1 - b if isinstance(b, int) else bit_of(z3.Not(b))


def both(a, b):
    if isinstance(a, int):
        return b if a else 0
    return both(b, a) if isinstance(b, int) else a if a.eq(b) else bit_of(z3.And(a, b))


def differ(a, b):
    if isinstance(a, int):
        return no(b) if a else b
    return differ(b, a) if isinstance(b, int) else 0 if a.eq(b) else bit_of(z3.Xor(a, b))


def bitwise(f, a, b):
    if isinstance(a, int) and isinstance(b, int):
        return sum(f(a >> k & 1, b >> k & 1) << k for k in range(WIDTH))
    return word(tuple(map(f, spread(a), spread(b))))


def flip(a):
    return a ^ 0xFFFFFFFF if isinstance(a, int) else tuple(map(no, a))


def shifted(a, n):
    """To the left for n > 0, to the right for n < 0."""
    if isinstance(a, int):
        return a << n & 0xFFFFFFFF if n >= 0 else a >> -n
    zero = (0,) * min(abs(n), WIDTH)
    return word((zero + a)[:WIDTH] if n >= 0 else (a + zero)[-WIDTH:])


def low(a, n):
    return a & ((1 << n) - 1) if isinstance(a, int) else word(a[:n] + (0,) * (WIDTH - n))


def equal(a, b):
    if isinstance(a, int) and isinstance(b, int):
        return int(a == b)
    rest = [differ(x, y) for x, y in zip(spread(a), spread(b))]
    if 1 in [r for r in rest if isinstance(r, int)]:
        return 0
    rest = [r for r in rest if not isinstance(r, int)]
    return bit_of(z3.Not(z3.Or(rest))) if rest else 1


class Fork(Exception):
    """The program branches on this condition."""


class Engine:
    """tools/chameleon/model.py for one engine at DIV 1.0, on formulas. It knows the
    instructions that the breakpoint programs use. `replay` checks it: every
    counterexample runs again on the golden model."""

    REGISTERS = ('pc', 'x', 'y', 'osr', 'isr', 'z', 'c', 't', 'tmo', 'wait_tmo', 'wait_cnt',
                 'delay', 'stalled', 'busy', 'out', 'before', 'flags', 'irq')

    def __init__(self, words, entry):
        self.words = words
        for r in self.REGISTERS:
            setattr(self, r, 0)
        self.pc = entry
        self.stack = ()
        self.oe = (0,) * 8
        self.mem = {}

    def copy(self):
        new = object.__new__(Engine)
        new.__dict__.update(self.__dict__)
        new.mem = dict(self.mem)
        return new

    def key(self):
        def name(v):
            return v if isinstance(v, int) else tuple(map(name, v)) if isinstance(v, tuple) else ('bit', v.get_id())
        return (tuple(name(getattr(self, r)) for r in self.REGISTERS) + self.stack
                + tuple(name(v) for v in self.oe) + tuple((a, name(v)) for a, v in sorted(self.mem.items())))

    def slot(self, pins, decide):
        """One slot. `decide(condition)` says which way a branch goes. Returns the
        address of the instruction that completed, or None."""
        completed = None
        if self.delay:
            self.delay -= 1
        else:
            pc, d = self.pc, self.words[self.pc]
            if self.run(d, pins, decide):
                completed, self.stalled, self.delay = pc, 0, d['delay']
            else:
                self.stalled = 1
        self.before = pins
        return completed

    def waits(self):
        d = self.words[self.pc]
        return self.stalled and d['name'] == 'wait' and d['src'] in (0, 2) and not d['tmo_en']

    def fetch(self, a):
        if a in self.mem:
            return self.mem[a]
        return self.words[a]['raw']

    def holds(self, d, pins):
        c, idx = d['cond'], d['idx']
        if c in (2, 4):
            r = 'x' if c == 2 else 'y'
            old = getattr(self, r)
            assert isinstance(old, int)
            setattr(self, r, old - 1 & 0xFFFF)
            return int(old != 0)
        if c in (6, 7):
            level = spread(pins)[idx]
            return level if c == 6 else no(level)
        if c in (16, 17):
            return int((self.flags >> idx & 1) == (c == 16))
        return {0: lambda: 1, 1: lambda: equal(self.x, 0), 3: lambda: equal(self.y, 0),
                5: lambda: no(equal(self.x, self.y)),
                10: lambda: self.z, 11: lambda: no(self.z), 12: lambda: self.c, 13: lambda: no(self.c),
                14: lambda: self.t, 15: lambda: no(self.t)}[c]()

    def run(self, d, pins, decide):
        name = d['name']
        after = self.pc + 1
        if name in ('jmp', 'call', 'ret'):
            if decide(self.holds(d, pins)):
                if name == 'ret':
                    after, self.stack = self.stack[-1], self.stack[:-1]
                else:
                    if name == 'call':
                        assert len(self.stack) < 2
                        self.stack += (after,)
                    after = d['addr']
        elif name == 'wait':
            if not self.wait(d, pins, decide):
                return False
        elif name == 'set':
            if d['dst'] == 1:
                mask, v = d['imm'] >> 8, d['imm'] & 255
                self.oe = tuple(v >> k & 1 if mask >> k & 1 else o for k, o in enumerate(self.oe))
            elif d['dst'] == 0:
                assert not d['imm'] & 255
            else:
                setattr(self, 'x' if d['dst'] == 2 else 'y', d['imm'])
        elif name == 'out':
            n = d['n'] or 32
            b = shifted(self.osr, n - 32)
            self.osr = shifted(self.osr, n)
            if d['dst'] == 1:
                oe = list(self.oe)
                for i in range(min(n, 8)):
                    oe[(3 + i) & 7] = spread(b)[i]
                self.oe = tuple(oe)
            elif d['dst'] in (2, 3):
                setattr(self, 'x' if d['dst'] == 2 else 'y', low(b, 16))
            else:
                assert d['dst'] == 4
        elif name == 'in':
            n, src = d['n'] or 32, d['src']
            if src == 0:
                p = spread(pins)
                v = word(p[1:8] + p[:1] + (0,) * 24)
            else:
                v = {1: self.x, 2: self.y, 3: 0, 6: self.osr}[src]
            self.isr = word(spread(low(v, n))[:n] + spread(self.isr)[:WIDTH - n])
        elif name == 'mov':
            dst = {2: 'x', 3: 'y', 4: 'isr', 5: 'osr', 7: 'tmo'}[d['dst']]
            v = [pins, self.x, self.y, 0, self.isr, self.osr][d['src']]
            assert d['op'] in (0, 1)
            if d['op']:
                v = flip(v)
            setattr(self, dst, v if dst in ('isr', 'osr') else low(v, 16))
        elif name == 'push':
            self.isr = 0
        elif name == 'evt':
            if d['action'] == 2:
                self.irq = 1
            else:
                self.flags = self.flags | d['mask'] if d['action'] == 0 else self.flags & ~d['mask']
        elif name in ('ld', 'st'):
            if not self.busy:
                self.busy = 1
                return False
            self.busy = 0
            assert not d['base']
            reg = ('x', 'y', 'xy', 'osr', 'isr')[d['reg']]
            if name == 'ld':
                v = self.fetch(d['off'])
                setattr(self, reg, v if reg in ('isr', 'osr') else low(v, 16))
            else:
                self.mem[d['off']] = (word(spread(self.x)[:16] + spread(self.y)[:16]) if reg == 'xy'
                                      else getattr(self, reg))
        elif name in isa.ALU_OPS:
            self.alu(name, d)
        else:
            assert name == 'nop', name
        self.pc = after
        return True

    def alu(self, name, d):
        dst = 'y' if d['dst'] else 'x'
        a = getattr(self, dst)
        b = (self.y if d['imm'] & 1 else self.x) if d['src_kind'] else d['imm']
        if name == 'add':
            r = word(term(a) + term(b))
            r, self.c = low(r, 16), spread(r)[16]
        elif name in ('sub', 'cmp'):
            r = low(word(term(a) - term(b)), 16)
            self.c = bit_of(z3.UGE(term(a), term(b)))
        elif name == 'and':
            r = bitwise(both, a, b)
        elif name == 'or':
            r = flip(bitwise(both, flip(a), flip(b)))
        elif name == 'xor':
            r = bitwise(differ, a, b)
        else:
            s = b & 31
            r = low(shifted(a, s if name == 'shl' else -s), 16)
            if s:
                self.c = spread(a)[16 - s if name == 'shl' else s - 1] if s <= 16 else 0
        self.z = equal(a, b) if name in ('sub', 'cmp') else equal(r, 0)
        if name != 'cmp':
            setattr(self, dst, r)

    def wait(self, d, pins, decide):
        src, pol, idx = d['src'], d['pol'], d['arg'] & 7
        if not self.stalled:
            if d['tmo_en']:
                self.t, self.wait_tmo = 0, self.tmo
            if src == 5:
                self.wait_cnt = self.x
        if src == 0:
            level = spread(pins)[idx]
            ok = level if pol else no(level)
        elif src == 2:
            ok = equal(bitwise(both, pins, shifted(self.x, -8)), low(self.x, 8))
            ok = ok if pol else no(ok)
        elif src == 3:
            ok = int((self.flags >> idx & 1) == pol)
            if ok and d['arg'] >> 3 & 1:
                self.flags ^= 1 << idx
        else:
            assert src == 5
            ok = int(self.wait_cnt == 0)
            self.wait_cnt -= not ok
        if decide(ok):
            self.wait_tmo = 0
            return True
        if d['tmo_en']:
            if not self.wait_tmo:
                self.t = 1
                return True
            self.wait_tmo -= 1
        return False


# ---------------------------------------------------------------- the two buses
class Wires:
    """A controller that plays a script and a device that answers, one fixed timing.
    Script: 'S', 'P', or the level of SDA in one clock: 0, 1 or a formula. 'Z' lets go
    of SDA after a clock. After the script the controller holds SCL low, or the bus is
    free."""

    LOW, HIGH = 22, 12

    def __init__(self):
        self.script, self.at = (), 0
        self.phase, self.timer = 'free', 0
        self.scl = self.sda = 1
        self.since = None              # slots since SDA was set in this low phase
        self.still = 0                 # slots without a change on any line
        self.d_sda = 1
        self.d_script = ()             # what the device puts on SDA, one level per clock
        self.lines = (1, 1, 1, 1)
        self.pulls = (0,) * 4          # the output enables one slot earlier
        self.pins = (15,) * 2
        self.falls = 0                 # falling edges of the device's SCL

    def copy(self):
        new = object.__new__(Wires)
        new.__dict__.update(self.__dict__)
        return new

    def key(self):
        def name(v):
            return tuple(map(name, v)) if isinstance(v, tuple) else ('bit', v.get_id()) if isinstance(v, z3.ExprRef) else v
        return tuple(name(v) for _, v in sorted(self.__dict__.items()))

    def play(self, script, device):
        self.script, self.at, self.d_script, self.falls = tuple(script), 0, tuple(device), 0

    def quiet(self):
        return self.at == len(self.script) and self.timer >= 99 and self.still >= 9

    def controller(self):
        scl, sda = self.lines[USCL], self.lines[USDA]
        self.timer = min(self.timer + 1, 99)
        item = self.script[self.at] if self.at < len(self.script) else None
        if self.phase == 'free':
            if isinstance(item, str) and item == 'S' and self.timer > self.LOW:
                self.sda, self.phase, self.timer = 0, 'start', 0
        elif self.phase == 'start':
            if self.timer > self.HIGH:
                self.scl, self.phase, self.timer, self.at = 0, 'low', 0, self.at + 1
        elif self.phase == 'low' and isinstance(item, str) and item == 'Z':
            if self.timer > 3:
                self.sda, self.at = 1, self.at + 1
        elif self.phase == 'low' and item is not None:
            if self.since is None:
                self.sda = {'S': 1, 'P': 0}[item] if isinstance(item, str) else item
                self.since = 0
            elif self.since < 4 or self.timer < self.LOW:
                self.since += 1
            else:
                self.scl, self.phase, self.since = 1, 'rise', None
        elif self.phase == 'rise':
            if scl:
                self.phase, self.timer = 'high', 0
        elif self.phase == 'high' and self.timer >= self.HIGH:
            if isinstance(item, str) and item == 'S':
                self.sda, self.phase, self.timer = 0, 'start', 0
            elif isinstance(item, str):
                self.sda, self.phase, self.timer, self.at = 1, 'free', 0, self.at + 1
            else:
                self.scl, self.phase, self.timer, self.at = 0, 'low', 0, self.at + 1

    def show(self, lines):
        """The lines of this slot. The device answers a falling edge of its SCL."""
        if self.lines[DSCL] and not lines[DSCL]:
            self.falls += 1
            self.d_sda, self.d_script = (self.d_script[0], self.d_script[1:]) if self.d_script else (1, ())
        steady = all(isinstance(d, int) and not d for d in map(differ, self.lines, lines))
        self.still = min(self.still + 1, 9) if steady else 0
        self.lines = lines

    def step(self, oe):
        """One slot with these output enables, as they are after the slot before.
        Returns the pins that the engine sees: two slots old, for the filter."""
        self.controller()
        pull, self.pulls = self.pulls, tuple(oe)
        drivers = (self.scl, self.sda, 1, self.d_sda)
        self.show(tuple(both(d, no(p)) for d, p in zip(drivers, pull)))
        seen, self.pins = self.pins[1], (word(self.lines + (0,) * 28), self.pins[0])
        return seen


# ---------------------------------------------------------------- the reference
class Position:
    """Where the bus is, in the words of the README of i2c_break: the address byte,
    the pointer and the device it was sent to, the register that this device is at if
    it counts up, and how many bytes came after the pointer or the address."""

    def __init__(self, tag=''):
        def var(name, width):
            return z3.ZeroExt(32 - width, z3.BitVec(name + tag, width))
        self.address = var('address', 8)
        self.pointer = var('pointer', 8)
        self.owner = var('owner', 7)
        self.register = var('register', 8)
        self.count = var('count', 16)

    def copy(self):
        new = object.__new__(Position)
        new.__dict__.update(self.__dict__)
        return new

    def own(self):
        return z3.LShR(self.address, 1) == self.owner

    def start(self, address):
        self.address, self.count = term(address), z3.BitVecVal(0, 32)

    def set_pointer(self, byte):
        self.pointer = self.register = term(byte)
        self.owner = z3.LShR(self.address, 1)

    def stops(self, b):
        """Does breakpoint `b` match the data byte that comes now?"""
        here = z3.And(self.own(), z3.LShR(self.address, 1) == b.device, self.address & 1 == b.read)
        if b.linear:
            return z3.And(here, self.register == b.register)
        return z3.And(here, self.pointer == b.register, self.count == b.index)

    def data(self):
        """That byte has passed."""
        self.register = z3.If(self.own(), (self.register + 1) & 0xFF, self.register)
        self.count = (self.count + 1) & 0xFFFF


class Breakpoint:
    def __init__(self, k, linear):
        def var(name, width):
            return z3.ZeroExt(32 - width, z3.BitVec('stop%d_%s' % (k, name), width))
        self.linear = linear
        self.device, self.register = var('device', 7), var('register', 8)
        self.read, self.index = var('read', 1), var('index', 16)


def host_words(host, program, slot, b):
    """The words that the host writes for `b`, as decoded instructions whose
    immediates are formulas. The host's function is run on numbers: every parameter
    bit flips its own bits of the words. That this describes the function is checked
    on random parameters."""
    import random
    widths = {'device': 7, 'register': 8, 'read': 1} | ({} if b.linear else {'index': 16})

    def words(**kw):
        return host.breakpoint(program, slot, kw['device'], kw['register'], kw['read'],
                               index=kw.get('index', 0), linear=b.linear)[1]
    zero = words(**dict.fromkeys(widths, 0))
    flips = {(n, k): [x ^ y for x, y in zip(words(**{**dict.fromkeys(widths, 0), n: 1 << k}), zero)]
             for n, w in widths.items() for k in range(w)}
    rng = random.Random(1)
    for _ in range(200):
        kw = {n: rng.getrandbits(w) for n, w in widths.items()}
        want = list(zero)
        for (n, k), f in flips.items():
            if kw[n] >> k & 1:
                want = [x ^ y for x, y in zip(want, f)]
        assert want == list(words(**kw)), 'the host function has another form'
    out = []
    for i, w in enumerate(zero):
        d = dict(isa.decode(w), raw=w)
        changed = [(n, k, f[i]) for (n, k), f in flips.items() if f[i]]
        if changed:
            assert all(f < 1 << 16 for _, _, f in changed) and 'imm' in d
            imm = term(d['imm'])
            for n, k, f in changed:
                imm = imm ^ z3.If(z3.Extract(k, k, getattr(b, n)) == 1, term(f), term(0))
            d['imm'] = word(imm)
        out.append(d)
    return out


# ---------------------------------------------------------------- the induction
class Proof:
    def __init__(self, source=CURRENT, host=wirebreak, kinds=(True, False, True, False), assume=True):
        self.program = p = asm.assemble(open(source, encoding='utf-8').read())[0]
        self.host = host
        self.words = {p.base + i: dict(isa.decode(w), raw=w) for i, w in enumerate(p.words)}
        self.words[p.labels['halfbit']]['raw'] = HALFBIT
        data = [a for n, a in p.labels.items() if n in DATA]
        self.dead = liveness.dead({p.base + i: w for i, w in enumerate(p.words)}, p.base, data)
        self.stops = [Breakpoint(k, linear) for k, linear in enumerate(kinds)]
        # The program writes address byte 1 and register 0 for "this device has no
        # pointer of its own". A breakpoint on a read of device 0 at register 0 is
        # the same number. I2C has no such device: 0x01 is the START byte, which
        # nobody may acknowledge (UM10204 3.1.12 and 3.1.15).
        self.assume = [z3.Not(z3.And(b.device == 0, b.read == 1, b.register == 0))
                       for b in self.stops] if assume else []
        for k, b in enumerate(self.stops):
            for i, d in enumerate(host_words(host, p, k, b)):
                self.words[p.labels['slot%d' % k] + i] = d
        self.queries = 0
        self.problems = []
        self.known = {}
        self.cases = []
        self.fresh = 0
        self.note = set()              # instructions that `run` writes down, see order.py
        self.routes = []               # (place, what happened, next place)

    def possible(self, *conditions):
        self.queries += 1
        solver = z3.Then('simplify', 'solve-eqs', 'bit-blast', 'sat').solver()
        solver.set('timeout', 20000)
        solver.add(*conditions)
        r = solver.check()
        if r == z3.unknown:
            raise RuntimeError('z3 gives no answer to ' + solver.sexpr())
        self.model = solver.model() if r == z3.sat else None
        return r == z3.sat

    # What the program keeps for each part of a position. `ahead` is 1 where the
    # program has checked a byte that it has not counted yet.
    def invariant(self, engine, at, ahead):
        labels = self.program.labels
        pairs = {'addr': at.address, 'ptr': at.pointer, 'owner': at.owner << 9,
                 'reg': at.register, 'index': (at.count - ahead) & 0xFFFF}
        return {n: (engine.fetch(labels[n]), v) for n, v in pairs.items() if n in labels}

    def havoc(self, engine, at, ahead):
        """Any memory that fits the invariant, any dead values."""
        for n, (_, v) in self.invariant(engine, at, ahead).items():
            engine.mem[self.program.labels[n]] = word(v)
        for n in ('byte', 'pos', 'key'):
            if n in self.program.labels:
                engine.mem[self.program.labels[n]] = word(self.byte(32))

    def byte(self, width=8):
        self.fresh += 1
        v = z3.BitVec('data%d' % self.fresh, width)
        return z3.ZeroExt(WIDTH - width, v) if width < WIDTH else v

    def completed(self, log, pc):
        """The log with instruction `pc`. The code in the breakpoint slots belongs to
        the host: it is one step, written down when it ends."""
        labels = self.program.labels
        if pc is None or not labels['slot0'] <= pc < labels['miss']:
            return log + (pc,) if pc in self.note else log
        return log if log and log[-1] == 'slots' else log + ('slots',) * bool(self.note)

    def run(self, engine, wires, assume, events):
        """Every way of the program from here until the bus is quiet:
        (engine, wires, conditions, number of stops, log). `events` names what is
        complete after an item of the script and after a clock of the device."""
        done, seen = [], set()
        todo = [(engine, wires, tuple(assume), 0, ())]
        while todo:
            e, w, path, stops, log = todo.pop()
            idle = 0
            for _ in range(20000):
                # So long that nothing is on its way behind the pins any more.
                idle = idle + 1 if w.quiet() and e.waits() else 0
                if idle == 9:
                    done.append((e, w, path, stops, log))
                    break
                at, falls, w = w.at, w.falls, w.copy()
                pins = w.step(e.oe[:4])
                if self.note:
                    log += tuple(events[k, n] for k, was, now in (('up', at, w.at), ('down', falls, w.falls))
                                 for n in range(was, now) if (k, n) in events)
                asked = []

                def decide(c):
                    if isinstance(c, int):
                        return bool(c)
                    asked.append(c)
                    raise Fork
                before, e = e, e.copy()
                try:
                    log = self.completed(log, e.slot(pins, decide))
                except Fork:
                    c = asked[0]
                    for way in (True, False):
                        more = c if way else z3.Not(c)
                        # A branch on data (jmp !x in the read path) does not matter
                        # for the position. Its condition is dropped: that adds cases.
                        free = all(str(v).startswith('data') for v in z3util_vars(c))
                        extra = path if free else path + (more,)
                        if not self.possible(*path, more):
                            continue
                        f = before.copy()
                        more_log = self.completed(log, f.slot(pins, lambda _, way=way: way))
                        mark = (f.key(), w.key(), tuple(p.get_id() for p in extra), stops, more_log)
                        if mark not in seen:
                            seen.add(mark)
                            self.keep.append((f, w, extra))
                            todo.append((f, w, extra, stops, more_log))
                    break
                if e.irq:              # the host lets the bus go on at once
                    e.irq, e.flags, stops = 0, e.flags | 1, stops + 1
            else:
                raise AssertionError('the bus never gets quiet')
        return done

    # The places between two bytes, and what can come next in each.
    #   free     no transfer         begun  a START, and no byte after it
    #   named    the device has its address, for a write
    #   written  a pointer or a data byte was written
    #   ended    a byte was refused
    #   waiting  a byte of a read waits for the controller
    AHEAD = {'waiting': 1}

    def events(self, place, wires):
        if place != 'waiting' or wires.lines[USDA]:     # else SDA is not the controller's
            if place != 'free':
                yield 'stop', None
            yield 'start', None
        if place == 'begun':
            for read in (0, 1):
                for refuse in (0, 1):
                    yield 'address', (read, refuse)
        if place in ('named', 'written'):
            for refuse in (0, 1):
                yield 'write', refuse
        if place == 'waiting':
            for last in (0, 1):
                yield 'read', last

    def prove(self, once=False):
        """Closes the induction, or fills `problems`. With `once`, each place is
        visited in one state of the engine only: enough to find the faults of a
        broken program, no proof."""
        self.keep = []
        engine = Engine(self.words, self.program.base)
        wires = Wires()
        for _ in range(100):
            engine.slot(wires.step(engine.oe[:4]), bool)
        first = self.settle('free', engine, wires)
        places, todo = {first: (engine, wires)}, [first]
        while todo:
            node = todo.pop(0)
            place = node[0]
            engine, wires = places[node]
            for event, arg in self.events(place, wires):
                for new_place, e, w, log in self.step(place, engine, wires, event, arg):
                    new = self.settle(new_place, e, w)
                    self.routes.append((node, log, new))
                    if new not in places and not (once and new_place in {n[0] for n in places}):
                        places[new] = (e, w)
                        todo.append(new)
        self.first = first
        self.places = sorted(n[0] for n in places)
        return not self.problems

    def settle(self, place, e, w):
        """The name of a place with the engine's state in it. A register that nothing
        reads any more gets any value, and so does one that holds data."""
        dead = self.dead[e.pc]
        for r in ('x', 'y', 'isr', 'osr'):
            if r in dead or not isinstance(getattr(e, r), int):
                setattr(e, r, word(self.byte(32 if r in ('isr', 'osr') else 16)))
        for r in ('z', 'c'):
            if r in dead or not isinstance(getattr(e, r), int):
                setattr(e, r, spread(word(self.byte(1)))[0])
        e.before = 0                   # only `wait edge` reads it, which `wait` refuses
        phase = e.fetch(self.program.labels['phase'])
        assert isinstance(phase, int)
        rest = tuple(v if isinstance(v, int) else 'data' for v in (e.x, e.y, e.isr, e.osr, e.z, e.c) + e.oe[:4] + w.lines)
        return (place, e.pc, e.stack, e.delay, e.t, e.tmo, e.wait_tmo, e.wait_cnt, phase, w.phase) + rest

    def step(self, place, engine, wires, event, arg):
        at = Position()
        reach = list(self.assume)
        if place == 'written' or place == 'named':
            reach.append(at.address & 1 == 0)
        if place == 'waiting':
            reach.append(at.address & 1 == 1)
        if place == 'written':         # a write counts from its own pointer
            reach += [at.own(), at.register == (at.pointer + at.count) & 0xFF]
        e, w = engine.copy(), wires.copy()
        self.havoc(e, at, self.AHEAD.get(place, 0))
        if place == 'named':
            reach.append(at.count == 0)
        now = at.copy()
        checked, new = False, None
        byte, answer = self.byte(), self.byte()
        levels, sent = ([spread(word(v))[7 - k] for k in range(8)] for v in (byte, answer))
        # `device` has the level after each falling edge of the device's SCL. `events`
        # has what is complete after an item of the script, or after a falling edge.
        if event == 'stop':
            script, device, new, events = ['P'], [], 'free', {('up', 0): 'P'}
        elif event == 'start':
            script, device, new, events = ['S'], [], 'begun', {('up', 0): 'S'}
        elif event == 'address':
            read, refuse = arg
            script = levels[:7] + [read, 1]
            device = [1] * 8 + [refuse] + (sent if read and not refuse else [])
            now.start(byte & 0xFE | read)
            new = 'ended' if refuse else 'waiting' if read else 'named'
            checked = new == 'waiting'
            events = {('up', 7): 'WR'[read], ('down', 9): 'kn'[refuse], ('down', 17): 'D'}
        elif event == 'write':
            script, device = levels + [1], [1] * 7 + [arg]
            new = 'ended' if arg else 'written'
            checked = place == 'written'
            events = {('up', 7): 'B', ('down', 8): 'kn'[arg]}
            if not checked:
                now.set_pointer(byte)
        else:
            # After its ACK the controller lets go of SDA: the next byte is the device's.
            script, device = [1] * 8 + [arg] + ['Z'] * (not arg), [] if arg else sent
            new = 'ended' if arg else 'waiting'
            checked = not arg
            events = {('up', 8): 'ax'[arg], ('down', 8): 'D'}
        w.play(script, device)
        want = [now.stops(b) for b in self.stops] if checked else []
        should = z3.Or(want) if checked else z3.BoolVal(False)
        after = now.copy()
        if checked:
            after.data()
        out = []
        for e2, w2, path, stops, log in self.run(e, w, reach, events):
            case = '%s, then %s%s' % (place, event, '' if arg is None else ' %s' % (arg,))
            self.cases.append((case, stops))
            # Each event has its number of clocks for the device. If the bus went
            # another way, the program has lost it, and there is nothing to follow.
            # A byte that waits is refused first, which takes one.
            clocks = int(place == 'waiting') if event in ('stop', 'start') else len(device) + 1
            if w2.falls != clocks or (new == 'free' and w2.lines != (1, 1, 1, 1)):
                if ('lost', case) not in self.known:
                    self.known['lost', case] = self.possible(*path)
                    self.problem('loses the bus', case, now, byte)
                continue
            if stops > 1:
                self.possible(*path)
                self.problem('stops twice', case, now, byte)
            self.wrong_stops(stops, should, case, path, now, byte)
            for n, (has, wants) in self.invariant(e2, after, self.AHEAD.get(new, 0)).items():
                if n == 'index' and new in ('free', 'begun', 'ended', 'named') and event != 'address':
                    continue           # the next address sets it
                if ('loses', n, case) in self.known:
                    continue
                if self.possible(*path, term(has) != term(wants)):
                    self.known['loses', n, case] = True
                    self.problem('loses its %s' % n, case, now, byte)
            out.append((new, e2, w2, log))
        return out

    def wrong_stops(self, stops, should, case, path, now, byte):
        """Every kind of wrong stop on this path, each with an example. The kinds
        differ in whether the device has a pointer of its own, whether its register
        has gone past 0xFF, and whether the breakpoint is on this address byte."""
        path = list(path) + [z3.Not(should) if stops else should]
        kinds = {'pointer of its own': now.own(), 'past 0xFF': z3.ULT(now.register, now.pointer),
                 'right address': z3.Or([b.device * 2 + b.read == now.address for b in self.stops])}
        ahead = (now.register - now.pointer) & 0xFF
        wishes = (now.count == int(case.startswith('waiting')), ahead == 0, ahead == 1, z3.ULE(now.count, 2), z3.ULE(ahead, 8))
        what = 'stops at the wrong byte' if stops else 'misses its byte'
        known = self.known.setdefault((what, case), [])
        path += [z3.Or([f != kind[n] for n, f in kinds.items()]) for kind in known]
        while self.possible(*path):
            short = []                 # for a short trace
            for wish in wishes:
                if self.possible(*path, *short, wish):
                    short.append(wish)
            self.possible(*path, *short)
            kind = {n: z3.is_true(self.model.eval(f, model_completion=True)) for n, f in kinds.items()}
            self.problem(what, case, now, byte, kind)
            known.append(kind)
            path.append(z3.Or([f != kind[n] for n, f in kinds.items()]))

    def problem(self, what, case, now, byte, kind=None):
        # The solver has just found values for this path: keep them as numbers.
        def number(v):
            return self.model.eval(v, model_completion=True).as_long()
        self.problems.append({
            'what': what, 'case': case, 'kind': kind, 'byte': number(byte),
            'position': {n: number(v) for n, v in vars(now).items()},
            'stops': [{n: v if n == 'linear' else number(v) for n, v in vars(b).items()} for b in self.stops]})


def z3util_vars(c):
    """The variables of a formula."""
    seen, found, todo = set(), [], [c]
    while todo:
        x = todo.pop()
        if x.get_id() in seen:
            continue
        seen.add(x.get_id())
        if z3.is_const(x) and x.decl().kind() == z3.Z3_OP_UNINTERPRETED:
            found.append(x)
        todo += x.children()
    return found


# ---------------------------------------------------------------- examples on the golden model
class Example:
    """Whole transfers with numbers, on the golden model. A transfer is
    (address byte, bytes); of a read, the bytes are what the device sends."""

    def __init__(self, proof, stops):
        self.program = p = proof.program
        self.words = {p.labels['halfbit']: HALFBIT}
        for slot, b in enumerate(stops):
            base, words = proof.host.breakpoint(p, slot, b['device'], b['register'], b['read'],
                                                index=b['index'], linear=b['linear'])
            self.words.update(enumerate(words, base))
        self.breakpoints = stops

    def expected(self, transfers):
        """What the README says, with numbers: (transfer, byte) of every stop."""
        out, owner, pointer, register = [], 0, 0, 0
        for t, (address, data) in enumerate(transfers):
            for n, _ in enumerate(data):
                count = n if address & 1 else n - 1
                if count < 0:
                    owner, pointer, register = address >> 1, data[0], data[0]
                elif address >> 1 == owner:
                    for b in self.breakpoints:
                        if (b['device'] << 1 | b['read']) == address and (
                                register == b['register'] if b['linear'] else
                                (pointer, count) == (b['register'], b['index'])):
                            out.append((t, n))
                            break
                    register = register + 1 & 0xFF
        return out

    def scripts(self, transfers):
        def levels(byte):
            return [byte >> 7 - k & 1 for k in range(8)]
        for address, data in transfers:
            script, device = ['S'] + levels(address) + [1], [1] * 8 + [0]
            for n, byte in enumerate(data):
                last = int(n == len(data) - 1)
                script += [1] * 8 + [last] if address & 1 else levels(byte) + [1]
                device += levels(byte) + [1] if address & 1 else [1] * 8 + [0]
            yield script + ['P'], device + [1]

    def model(self, transfers, history=None):
        """The golden model: (transfer, byte) of every stop. `history` gets the
        registers after every slot."""
        bench, wires, out = golden.Bench(self.program, self.words), Wires(), []
        wires.timer, engine = 99, bench.engine
        for t, (script, device) in enumerate(self.scripts(transfers)):
            wires.play(script, device)
            while not (wires.at == len(script) and wires.timer > 60):
                wires.controller()
                bench.slot((not wires.scl, not wires.sda, 0, not wires.d_sda))
                wires.show(tuple(bench.lines >> k & 1 for k in range(4)))
                if history is not None:
                    history.append([getattr(engine, r) for r in COMPARED])
                if engine.irq:
                    engine.irq = False
                    bench.model.flags |= 1
                    out.append((t, (wires.falls - 1) // 9 - 1))
        return out

    def formulas(self, transfers):
        """The same with the `Engine` of this file: the registers after every slot."""
        p, history = self.program, []
        words = {p.base + i: w for i, w in enumerate(p.words)} | self.words
        engine, wires = Engine({a: dict(isa.decode(w), raw=w) for a, w in words.items()}, p.base), Wires()
        for _ in range(golden.BOOT):
            engine.slot(15, bool)
        wires.timer = 99
        for script, device in self.scripts(transfers):
            wires.play(script, device)
            while not (wires.at == len(script) and wires.timer > 60):
                engine.slot(wires.step(engine.oe[:4]), bool)
                if engine.irq:
                    engine.irq, engine.flags = 0, engine.flags | 1
                history.append([getattr(engine, r) for r in COMPARED])
        return history


def transfers_of(problem):
    """Transfers from the start that lead to a problem of the proof."""
    at = problem['position']
    here = at['address'] >> 1 == at['owner']
    read, count = at['address'] & 1, at['count']
    if read:                           # the register before this transfer began
        ahead = (at['register'] - at['pointer'] - (count if here else 0)) & 0xFF
        return [(at['owner'] << 1, [at['pointer']] + [0] * ahead), (at['address'], [0] * (count + 1))]
    return [(at['address'], [at['pointer']] + [0] * count + [problem['byte']])]


def text(transfers, stops):
    """S 90 05* P: a star is a stop."""
    return ' '.join('S %02x %s P' % (a, ' '.join('%02x%s' % (b, '*' if (t, n) in stops else '')
                                                 for n, b in enumerate(data)))
                    for t, (a, data) in enumerate(transfers))


def load_host(path):
    """The host module that belongs to an old version of the program."""
    spec = importlib.util.spec_from_file_location('chameleon.old_host', path)
    host = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(host)
    return host


def faults(source, host, linear):
    """The kinds of wrong stops of a program: {kind: (transfers, stops)}. Each has run on
    the golden model, which has to disagree with the README in the same way."""
    proof, found = Proof(source, host, kinds=(linear,)), {}
    proof.prove(once=True)
    for p in proof.problems:
        if p['kind']:
            kind = (p['what'],) + tuple(('' if yes else 'not ') + n for n, yes in p['kind'].items())
            transfers, example = transfers_of(p), Example(proof, p['stops'])
            if sum(len(d) for _, d in transfers) > 12 or kind in found:
                continue
            stops, wanted = example.model(transfers), example.expected(transfers)
            assert stops != wanted, 'the golden model does not show it'
            found[kind] = (text(transfers, stops), p['stops'][0], text(transfers, wanted))
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--long', action='store_true', help='four breakpoints at once, two of each kind')
    args = ap.parse_args()
    ok = True
    for kinds in [(True,), (False,)] + [(True, False, True, False)] * args.long:
        t = time.time()
        proof = Proof(kinds=kinds)
        good = proof.prove()
        stops = sum(n for _, n in proof.cases)
        ok = ok and good and stops
        print('%s: %s. %d places, %d ways through a byte, %d with a stop, %d questions to z3, %.0f s'
              % (' + '.join('linear' if k else 'index' for k in kinds), 'proved' if good else 'NOT PROVED',
                 len(proof.places), len(proof.cases), stops, proof.queries, time.time() - t))
        for p in proof.problems[:5]:
            print('   ', p)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
