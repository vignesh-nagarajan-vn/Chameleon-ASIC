"""Every path through a program, as a graph (docs/isa.md is the only source).

A node is what an engine knows when it issues an instruction: PC, registers, the levels it
drives. A bit from the host or from a pin is unknown, and where the program looks at one, the
graph forks. Everything else is followed exactly, loop counters included.

An edge is a list of steps in the order in which they happen:
    ('ticks', n)           n ticks pass
    ('pin', signal, new)   the engine moves a signal: 0, 1, or 'z' for released to nobody
    ('sample', signal)     the engine reads a signal on this tick
    ('wait', who, name)    the engine waits for somebody else, for 0 ticks or more
    ('see', signal, age)   the engine waits until it sees a level that it has set itself,
                           `age` ticks after it set it
"""

from .. import isa

FORK_BITS = 4          # OUT x or y with this many unknown bits forks, with more it stays unknown
AGE_LIMIT = 40         # ticks after which a released line is taken as settled
MASK32 = 0xFFFFFFFF


class TooHard(Exception):
    """The program does something this reading does not follow."""


class Signal:
    """One wire. `drive` is 'push' (out level while oe is on) or 'open' (pulled low or
    released). `pull` is the level of a wire nobody drives: 1, 0, or None for unknown."""

    def __init__(self, name, pin, drive='push', pull=None, other=False):
        self.name, self.pin, self.drive, self.pull, self.other = name, pin, drive, pull, other

    def level(self, out, oe):
        o, e = out >> self.pin & 1, oe >> self.pin & 1
        if self.drive == 'open-drain pad':          # the crossbar's od bit: value 0 drives low
            return 0 if e and not o else 1
        if e:
            return o
        return 'z' if self.pull is None else self.pull


class Bits:
    """32 bits, each 0, 1 or unknown."""
    __slots__ = ('v', 'k')

    def __init__(self, v, k=MASK32):
        self.k = k & MASK32
        self.v = v & self.k

    def key(self):
        return self.v, self.k

    def shift(self, n):                              # n > 0: left. Zeros come in
        if n >= 0:
            return Bits(self.v << n, self.k << n | (1 << n) - 1)
        n = -n
        return Bits(self.v >> n, self.k >> n | (MASK32 << 32 - n if n else 0))

    def join(self, other):                           # OR of two values
        return Bits(self.v | other.v, (self.k & other.k) | self.v | other.v)

    def low(self, n):
        m = (1 << n) - 1
        return Bits(self.v & m, self.k | ~m)

    def number(self, width=16):
        m = (1 << width) - 1
        return self.v & m if self.k & m == m else None

    def reverse(self, width):
        f = lambda x: int(format(x & (1 << width) - 1, '0%db' % width)[::-1], 2)
        return Bits(f(self.v), f(self.k) | ~((1 << width) - 1))

    def invert(self, width):
        m = (1 << width) - 1
        return Bits(~self.v & m, self.k | ~m)


UNKNOWN = Bits(0, 0)


class State:
    FIELDS = ('pc', 'x', 'y', 'osr', 'osr_n', 'isr', 'isr_n', 'z', 'c', 't', 'stack', 'tmo', 'out', 'oe', 'word', 'age')
    __slots__ = FIELDS

    def __init__(self, **kw):
        for f in self.FIELDS:
            setattr(self, f, kw[f])

    def copy(self, **kw):
        s = State.__new__(State)
        for f in self.FIELDS:
            setattr(s, f, kw[f] if f in kw else getattr(self, f))
        return s

    def key(self):
        return (self.pc, self.x, self.y, self.osr.key(), self.osr_n, self.isr.key(), self.isr_n, self.z, self.c,
                self.t, self.stack, self.tmo, self.out, self.oe, self.word, self.age)


def pattern(text):
    """'0b1x' or a number: a host word with known and unknown bits."""
    if isinstance(text, int):
        return Bits(text)
    s = text.replace('_', '').replace(' ', '').lower()
    if s.startswith('0b'):
        s = s[2:]
        if len(s) > 32 or set(s) - set('01x'):
            raise ValueError('not a word: %r' % text)
        s = s.rjust(32, '0')
        return Bits(int(s.replace('x', '0'), 2), int(s.replace('0', '1').replace('x', '0'), 2))
    if s == 'any':
        return UNKNOWN
    return Bits(int(s, 0))


class Graph:
    """nodes: list of State. edges[i]: list of (steps, next node). lines[i]: address."""

    def __init__(self, words, config, signals, base=0, tx=None, tx_repeat=0, unknown_words=(), limit=400000):
        self.words = [isa.decode(w) for w in words]
        self.raw = list(words)
        self.base = base
        self.cfg = config
        self.signals = signals
        self.tx = [[pattern(a) for a in (e if isinstance(e, list) else [e])] for e in (tx or ['any'])]
        self.tx_repeat = tx_repeat                   # after the last entry the list goes on from here
        self.unknown_words = set(unknown_words)
        self.watched = [s for s in signals if s.drive != 'push' or s.other]
        self.nodes, self.edges, self.index = [], [], {}
        self.stores = any(d['name'] == 'st' for d in self.words)
        start = State(pc=config.entry, x=0, y=0, osr=Bits(0), osr_n=0, isr=Bits(0), isr_n=0, z=0, c=0, t=0,
                      stack=(), tmo=0, out=0, oe=0, word=0, age=(AGE_LIMIT,) * len(self.watched))
        todo = [self.node(start)]
        while todo:
            i = todo.pop()
            out = []
            for steps, nxt in self.step(self.nodes[i]):
                known = len(self.nodes)
                j = self.node(nxt) if nxt is not None else None
                if j is not None and j == known:
                    todo.append(j)
                    if len(self.nodes) > limit:
                        raise TooHard('more than %d states' % limit)
                out.append((steps, j))
            self.edges[i] = out

    def node(self, state):
        k = state.key()
        if k not in self.index:
            self.index[k] = len(self.nodes)
            self.nodes.append(state)
            self.edges.append([])
        return self.index[k]

    # ------------------------------------------------------------------ one instruction

    def advance(self, pc):
        return self.cfg.wrap_bottom if pc == self.cfg.wrap_top else pc + 1 & 1023

    def levels(self, out, oe):
        return [s.level(out, oe) for s in self.signals]

    def pins(self, s, out, oe):
        """New pin state. Returns (state, steps for the signals that moved)."""
        before, after = self.levels(s.out, s.oe), self.levels(out, oe)
        steps = [('pin', sig.name, b) for sig, a, b in zip(self.signals, before, after) if a != b]
        moved = {x[1] for x in steps}
        age = tuple(0 if w.name in moved else a for w, a in zip(self.watched, s.age))
        return s.copy(out=out, oe=oe, age=age), steps

    def side(self, s, d):
        n = self.cfg.side_count
        if not d['ss_en'] or not n:
            return s, []
        out = s.out
        for i in range(n):
            pin = self.cfg.side_base + i & 7
            out = out & ~(1 << pin) | (d['ss'] >> i & 1) << pin
        return self.pins(s, out, s.oe)

    def later(self, s, ticks):
        return s.copy(age=tuple(min(AGE_LIMIT, a + ticks) for a in s.age))

    def step(self, s):
        at = s.pc - self.base
        if not 0 <= at < len(self.words):
            raise TooHard('runs into address %d, outside the program' % s.pc)
        d = self.words[at]
        if d['illegal']:
            return
        s, first = self.side(s, d)
        side_pins = {self.cfg.side_base + i & 7 for i in range(self.cfg.side_count)} if d['ss_en'] else set()
        for steps, nxt in self.execute(s, d, side_pins):
            if nxt is None:
                yield first + steps, None
                continue
            wait = 1 + d['delay']
            yield first + steps + [('ticks', wait)], self.later(nxt, wait)

    def own(self, pin):
        for w, sig in enumerate(self.watched):
            if sig.pin == pin:
                return w, sig
        return None, None

    def named(self, pin):
        for sig in self.signals:
            if sig.pin == pin:
                return sig
        return None

    def level_seen(self, s, pin):
        """What the engine reads on a pin: (value or None, steps). A line that it holds low
        itself reads 0. A released line can be held by others only if `other` says so."""
        sig = self.named(pin)
        if sig is None:
            return None, []
        read = [('sample', sig.name)]
        lvl = sig.level(s.out, s.oe)
        if lvl == 'z' or (lvl == 1 and sig.drive != 'push' and sig.other) or (sig.other and not s.oe >> pin & 1):
            return None, read
        w, _ = self.own(pin)
        if w is not None and s.age[w] < 8:           # too soon to be sure of the level
            return None, read
        return lvl, read

    def execute(self, s, d, side_pins):
        name = d['name']
        go = lambda **kw: s.copy(pc=self.advance(s.pc), **kw)
        if name == 'nop':
            yield [], go()
        elif name == 'halt':
            yield [], None
        elif name in ('jmp', 'call', 'ret'):
            yield from self.flow(s, d, name)
        elif name == 'wait':
            yield from self.wait(s, d)
        elif name == 'set':
            yield from self.set(s, d, side_pins)
        elif name == 'out':
            yield from self.out(s, d, side_pins)
        elif name == 'in':
            yield from self.shift_in(s, d)
        elif name == 'mov':
            yield from self.mov(s, d, side_pins)
        elif name == 'pull':
            if d['block']:
                for word, k in self.host_words(s):
                    yield [('wait', 'host', 'pull')], go(**self.loaded(word), word=k)
            else:
                for word, k in self.host_words(s):
                    yield [], go(**self.loaded(word), word=k)
                yield [], go(osr_n=0)
        elif name == 'push':
            yield [('wait', 'host', 'push')] if d['block'] else [], go(isr=Bits(0), isr_n=0)
        elif name == 'lane':
            raise TooHard('uses a lane')
        elif name == 'evt':
            yield [], go()
        elif name in ('ld', 'st'):
            yield from self.memory(s, d, name)
        else:
            yield from self.alu(s, d, name)

    def loaded(self, word):
        n = self.cfg.pull_bits
        return dict(osr=word if self.cfg.out_right else word.shift(32 - n), osr_n=n)

    def host_words(self, s):
        k = s.word
        nxt = k + 1 if k + 1 < len(self.tx) else self.tx_repeat
        return [(w, nxt) for w in self.tx[k]]

    # flow

    def flow(self, s, d, name):
        cond, i = isa.CONDS[d['cond']], d['idx']
        kw, steps, true = {}, [], None
        if cond == 'always':
            true = True
        elif cond in ('!x', '!y', 'x--', 'y--'):
            r = cond.strip('!-')
            v = getattr(s, r)
            if v is not None:
                true = v == 0 if cond[0] == '!' else v != 0
            if cond[-1] == '-':
                kw[r] = None if v is None else v - 1 & 0xFFFF
        elif cond == 'x!=y':
            true = None if s.x is None or s.y is None else s.x != s.y
        elif cond in ('pin', '!pin'):
            v, steps = self.level_seen(s, i)
            true = None if v is None else v == (cond == 'pin')
        elif cond in ('osre', '!osre'):
            true = (s.osr_n == 0) == (cond == 'osre')
        elif cond.strip('!') in ('z', 'c', 't'):
            v = getattr(s, cond.strip('!'))
            true = None if v is None else bool(v) == (cond[0] != '!')
        elif cond in ('lane', '!lane'):
            raise TooHard('uses a lane')
        for take in ([True, False] if true is None else [true]):
            k = dict(kw)
            if true is None and cond in ('!x', '!y') and take:
                k[cond[1]] = 0
            if true is None and cond in ('x--', 'y--') and not take:
                k[cond[0]] = 0xFFFF
            if name == 'ret':
                if not take:
                    yield steps, s.copy(pc=self.advance(s.pc), **k)
                elif not s.stack:
                    yield steps, None
                else:
                    yield steps, s.copy(pc=s.stack[-1], stack=s.stack[:-1], **k)
            elif not take:
                yield steps, s.copy(pc=self.advance(s.pc), **k)
            elif name == 'call':
                if len(s.stack) == 2:
                    yield steps, None
                else:
                    yield steps, s.copy(pc=d['addr'], stack=s.stack + (self.advance(s.pc),), **k)
            else:
                yield steps, s.copy(pc=d['addr'], **k)

    # wait

    def wait(self, s, d):
        src, pol, timed = isa.WAIT_SRCS[d['src']], d['pol'], d['tmo_en']
        go = lambda st, **kw: st.copy(pc=self.advance(st.pc), **kw)
        if src == 'ticks':
            if s.x is None:
                yield [('wait', 'data', 'ticks')], go(s)
            else:
                yield [('ticks', s.x)], go(self.later(s, s.x))
            return
        idx = d['arg'] & 7
        if src in ('pin', 'edge'):
            sig = self.named(idx)
            w, own = self.own(idx)
            name = sig.name if sig else 'pin %d' % idx
            if own is not None and src == 'pin':
                lvl = own.level(s.out, s.oe)
                if lvl == pol:
                    steps = [('see', name, s.age[w])] if s.age[w] < AGE_LIMIT else []
                    if own.other:
                        steps.append(('wait', 'other', name))
                    yield steps + [('sample', name)], go(s, **({'t': 0} if timed else {}))
                    if not timed or not own.other:
                        return
                elif not own.other or lvl == 0:
                    if timed and s.tmo is not None:              # the engine holds the level itself
                        yield [('ticks', s.tmo)], go(self.later(s, s.tmo), t=1)
                        return
                    if lvl == 0:
                        return                                   # waits for ever
            done = [('wait', 'other', name), ('sample', name)]
        elif src == 'lane':
            raise TooHard('uses a lane')
        else:
            done = [('wait', 'other', src)]
        yield done, go(s, **({'t': 0} if timed else {}))
        if timed:
            if s.tmo is None:
                yield [('wait', 'data', 'timeout')], go(s, t=1)
            else:
                yield [('ticks', s.tmo)], go(self.later(s, s.tmo), t=1)

    # pins and data

    def put(self, s, what, side_pins, changes):
        """Write {pin: 0, 1 or None} to the outputs or their enables. Forks on unknown bits of
        the pins that belong to a signal."""
        forks = [dict()]
        for pin, v in changes.items():
            if v is None:
                if self.named(pin) is None:
                    v = 0
                else:
                    forks = [dict(f, **{str(pin): b}) for f in forks for b in (0, 1)]
                    continue
            for f in forks:
                f[str(pin)] = v
        for f in forks:
            out, oe = s.out, s.oe
            for pin, v in ((int(p), v) for p, v in f.items()):
                if what == 'pins' and pin not in side_pins:
                    out = out & ~(1 << pin) | v << pin
                if what == 'pindirs':
                    oe = oe & ~(1 << pin) | v << pin
            t, steps = self.pins(s, out, oe)
            yield steps, t.copy(pc=self.advance(s.pc))

    def set(self, s, d, side_pins):
        what = isa.SET_DSTS[d['dst']]
        if what in ('x', 'y'):
            yield [], s.copy(pc=self.advance(s.pc), **{what: d['imm']})
            return
        mask, value = d['imm'] >> 8, d['imm'] & 255
        yield from self.put(s, what, side_pins, {p: value >> p & 1 for p in range(8) if mask >> p & 1})

    def out(self, s, d, side_pins):
        n = d['n'] or 32
        if s.osr_n == 0 and self.cfg.autopull:
            for word, k in self.host_words(s):
                t = s.copy(word=k, **self.loaded(word))
                for steps, nxt in self.shift_out(t, d, n, side_pins):
                    yield [('wait', 'host', 'pull')] + steps, nxt
        else:
            yield from self.shift_out(s, d, n, side_pins)

    def shift_out(self, s, d, n, side_pins):
        if self.cfg.out_right:
            b, osr = s.osr.low(n), s.osr.shift(-n)
        else:
            b, osr = s.osr.shift(n - 32), s.osr.shift(n)
        s = s.copy(osr=osr, osr_n=max(0, s.osr_n - n))
        what = isa.OUT_DSTS[d['dst']]
        go = lambda **kw: s.copy(pc=self.advance(s.pc), **kw)
        if what in ('pins', 'pindirs'):
            bit = lambda i: b.v >> i & 1 if b.k >> i & 1 else None
            yield from self.put(s, what, side_pins, {self.cfg.out_base + i & 7: bit(i) for i in range(min(n, 8))})
        elif what in ('x', 'y'):
            for v in self.values(b, n):
                yield [], go(**{what: v})
        elif what == 'null':
            yield [], go()
        elif what == 'isr':
            yield [], go(isr=b, isr_n=n)
        elif what == 'pc':
            if b.number(10) is None:
                raise TooHard('jumps to an address from the host')
            yield [], s.copy(pc=b.number(10))
        else:
            raise TooHard('uses a lane')

    def values(self, b, n):
        """The numbers an unknown value can be, or [None] if they are too many to fork."""
        v = b.number(16)
        if v is not None:
            return [v]
        free = [i for i in range(16) if not b.k >> i & 1]
        if len(free) > FORK_BITS:
            return [None]
        return [b.v & 0xFFFF | sum((c >> j & 1) << i for j, i in enumerate(free)) for c in range(1 << len(free))]

    def shift_in(self, s, d):
        n, src = d['n'] or 32, isa.IN_SRCS[d['src']]
        steps = []
        if src == 'pins':
            steps = [('sample', sig.name) for sig in self.signals if (sig.pin - self.cfg.in_base & 7) < n]
            v = UNKNOWN.low(8)
        elif src == 'lane' or src == 'crc':
            raise TooHard('uses a lane')
        else:
            v = self.source(s, src)
        part = v.low(n)
        if self.cfg.in_right:
            isr = s.isr.shift(-n).join(part.shift(32 - n))
        else:
            isr = s.isr.shift(n).join(part)
        count = min(32, s.isr_n + n)
        if self.cfg.autopush and count >= self.cfg.push_bits:
            steps, isr, count = steps + [('wait', 'host', 'push')], Bits(0), 0
        yield steps, s.copy(pc=self.advance(s.pc), isr=isr, isr_n=count)

    def source(self, s, src):
        if src in ('x', 'y'):
            v = getattr(s, src)
            return Bits(0, 0xFFFF0000) if v is None else Bits(v)
        if src == 'null':
            return Bits(0)
        if src in ('isr', 'osr'):
            return getattr(s, src)
        return UNKNOWN

    def mov(self, s, d, side_pins):
        dst, src, op = isa.MOV_DSTS[d['dst']], isa.MOV_SRCS[d['src']], isa.MOV_OPS[d['op']]
        if dst == 'lsel' or src == 'lane':
            raise TooHard('uses a lane')
        steps = [('sample', sig.name) for sig in self.signals] if src == 'pins' else []
        v = UNKNOWN.low(8) if src == 'pins' else self.source(s, src)
        width = {'pins': 8, 'pindirs': 8, 'x': 16, 'y': 16, 'tmo': 16, 'pc': 10}.get(dst, 32)
        v = v.low(width) if width < 32 else v
        v = v.reverse(width) if op == '::' else v.invert(width) if op == '~' else v
        go = lambda **kw: s.copy(pc=self.advance(s.pc), **kw)
        if dst in ('pins', 'pindirs'):
            for st, nxt in self.put(s, dst, side_pins, {i: (v.v >> i & 1 if v.k >> i & 1 else None) for i in range(8)}):
                yield steps + st, nxt
        elif dst in ('x', 'y'):
            for n in self.values(v, 16):
                yield steps, go(**{dst: n})
        elif dst == 'tmo':
            yield steps, go(tmo=v.number(16))
        elif dst == 'isr':
            yield steps, go(isr=v, isr_n=0)
        elif dst == 'osr':
            yield steps, go(osr=v, osr_n=32)
        elif dst == 'pc':
            if v.number(10) is None:
                raise TooHard('jumps to an unknown address')
            yield steps, s.copy(pc=v.number(10))
        else:
            raise TooHard('mov to %s' % dst)

    def memory(self, s, d, name):
        base, reg = isa.MEM_BASES[d['base']], (isa.LD_REGS if name == 'ld' else isa.ST_REGS)[d['reg']]
        kw = {}
        addr = d['off']
        if base != 'abs':
            v = getattr(s, base)
            addr = None if v is None else v + d['off'] & 1023
            if d['inc']:
                kw[base] = None if v is None else v + 1 & 0xFFFF
        steps = [('ticks', 1)]
        s = self.later(s, 1)
        if name == 'ld':
            at = None if addr is None else addr - self.base
            known = at is not None and 0 <= at < len(self.raw) and addr not in self.unknown_words and not self.stores
            w = Bits(self.raw[at]) if known else UNKNOWN
            if reg == 'pc':
                if not known:
                    raise TooHard('jumps through a table with an unknown index')
                yield steps, s.copy(pc=w.number(10), **kw)
                return
            if reg in ('x', 'xy'):
                kw['x'] = w.number(16)
            if reg == 'y':
                kw['y'] = w.number(16)
            if reg == 'xy':
                kw['y'] = w.shift(-16).number(16)
            if reg == 'osr':
                kw.update(osr=w, osr_n=32)
            if reg == 'isr':
                kw.update(isr=w, isr_n=32)
        yield steps, s.copy(pc=self.advance(s.pc), **kw)

    def alu(self, s, d, name):
        r = 'xy'[d['dst']]
        a = getattr(s, r)
        b = d['imm'] if not d['src_kind'] else getattr(s, 'xy'[d['imm'] & 1])
        z = c = res = None
        if name == 'and' and (a == 0 or b == 0):
            res = 0
        elif name in ('sub', 'xor', 'cmp') and d['src_kind'] and 'xy'[d['imm'] & 1] == r:
            res, c = 0, 1
        elif a is not None and b is not None:
            if name == 'add':
                res, c = a + b & 0xFFFF, a + b >> 16
            elif name in ('sub', 'cmp'):
                res, c = a - b & 0xFFFF, int(a >= b)
            elif name in ('and', 'or', 'xor'):
                res = a & b if name == 'and' else a | b if name == 'or' else a ^ b
            else:
                n = b & 31
                wide = a << n if name == 'shl' else a
                res = wide & 0xFFFF if name == 'shl' else a >> n
                c = s.c if n == 0 else (wide >> 16 & 1 if name == 'shl' else a >> n - 1 & 1)
        if name in ('and', 'or', 'xor'):
            c = s.c
        go = lambda res, z, c: s.copy(pc=self.advance(s.pc), z=z, c=c, **({} if name == 'cmp' else {r: res}))
        if res is not None:
            yield [], go(res, int(res == 0), c)
            return
        mask = b if name == 'and' and b is not None else None
        if mask is not None and bin(mask).count('1') <= FORK_BITS:          # AND with a few bits: follow each value
            for v in self.values(Bits(0, 0xFFFFFFFF & ~mask), 16):
                yield [], go(v, int(v == 0), c)
            return
        yield [], go(None, None, c)
