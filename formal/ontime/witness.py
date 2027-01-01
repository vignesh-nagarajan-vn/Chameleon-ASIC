"""A real run for a deadline: host words, pin levels and flags that take the shortest way.

The explorer says: from the take at P to the ask at L at least n ticks pass. This file walks
that way with symbols in place of data and lets z3 find the data. The result is a scenario
that the golden model and the RTL can run. If the shortest way needs data that cannot exist,
the next one is tried, and the scenario says how many ticks it takes.
"""

import heapq
import time

import z3
import z3.z3util

from explorer import (C as CFLAG, CELLS, EV, IK, IN, IV, LSEL, M16, M32, OK, ON, OV, PC, PV, STACK, T as TFLAG, TK, TV,
                      XK, XV, YK, YV, Z as ZFLAG, isa)

BIG = 1 << 40


def const(v):
    return isinstance(v, int)


def bv(v, width):
    return z3.BitVecVal(v, width) if const(v) else v


def simp(v):
    if const(v):
        return v
    v = z3.simplify(v)
    return v.as_long() if z3.is_bv_value(v) else v


def fit(v, a, b):
    """Zero-extend or cut from a to b bits."""
    if const(v):
        return v & (1 << b) - 1
    if b > a:
        return z3.ZeroExt(b - a, v)
    return simp(z3.Extract(b - 1, 0, v)) if b < a else v


def op2(f, a, b, width):
    if const(a) and const(b):
        return f(a, b) & (1 << width) - 1
    return simp(f(bv(a, width), bv(b, width)))


def shl(v, n, width):
    if n >= width:
        return 0
    return v << n & (1 << width) - 1 if const(v) else simp(v << n)


def shr(v, n, width):
    if n >= width:
        return 0
    return v >> n if const(v) else simp(z3.LShR(v, n))


def rev(v, width):
    if const(v):
        return int(format(v, '0%db' % width)[::-1], 2)
    return simp(z3.Concat(*[z3.Extract(i, i, v) for i in range(width)]))


class Impossible(Exception):
    pass


class Sym:
    """One engine with symbols. `tick` counts from the first issue."""

    FIELDS = ('pc', 'x', 'y', 'osr', 'osrn', 'isr', 'isrn', 'z', 'c', 't', 'stack', 'tmo', 'tick', 'takes', 'gives')

    def __init__(self, ex, state=None):
        self.ex, self.cfg = ex, ex.cfg
        self.start = None
        self.pc, self.tick, self.takes, self.gives = self.cfg['entry'], 0, 0, 0
        self.x = self.y = self.osr = self.osrn = self.isr = self.isrn = self.z = self.c = self.t = self.tmo = 0
        self.stack = ()
        self.pins = {}              # (tick, pin): 0, 1 or a variable
        self.flags = []             # (tick, flag, level)
        self.lanes = []             # (tick, status bit, level)
        self.fifo = []              # (tick, 'txe' or 'rxf', level)
        self.mem, self.first = {}, {}
        self.words, self.asked = [], []     # host words, and values read from lane, crc and cycles
        self.took, self.gave = [], []       # ticks of takes and gives
        self.stops = []                     # (tick, address, source, index, level) of waits for a pin or a flag
        self.free = 0
        self.cons = []
        if state:
            self.place(state)

    def place(self, s):
        """Begin in a listed state: known bits as listed, the others free."""
        def part(name, v, k, width):
            full = (1 << width) - 1
            if k & full == full:
                return v
            x = z3.BitVec('s_' + name, width)
            self.cons.append(x & k == v)
            return x
        bit = lambda name, v: v if v < 2 else z3.BitVec('s_' + name, 1)
        self.pc = s[PC]
        self.x, self.y = part('x', s[XV], s[XK], 16), part('y', s[YV], s[YK], 16)
        self.osr, self.isr = part('osr', s[OV], s[OK], 32), part('isr', s[IV], s[IK], 32)
        self.osrn, self.isrn = max(s[ON], 0), max(s[IN], 0)
        self.z, self.c, self.t = bit('z', s[ZFLAG]), bit('c', s[CFLAG]), bit('t', s[TFLAG])
        self.stack, self.tmo = tuple(s[STACK]), part('tmo', s[TV], s[TK], 16)
        for q, a in enumerate(self.ex.cells):
            v, k = s[CELLS][2 * q:2 * q + 2]
            self.mem[a] = self.first[a] = part('m%d' % a, v, k, 32)
        self.start = {'pc': self.pc, 'x': self.x, 'y': self.y, 'osr': self.osr, 'isr': self.isr, 'osr_bits': self.osrn,
                      'isr_bits': self.isrn, 'z': self.z, 'c': self.c, 't': self.t, 'tmo': self.tmo,
                      'stack': list(self.stack), 'lsel': s[LSEL] & 1, 'out': s[PV], 'oe': s[EV]}

    def copy(self):
        q = Sym.__new__(Sym)
        q.__dict__.update(self.__dict__)
        for f in ('pins', 'flags', 'lanes', 'fifo', 'mem', 'first', 'words', 'asked', 'took', 'gave', 'stops', 'cons'):
            setattr(q, f, getattr(self, f).copy())
        return q

    def var(self, width):
        self.free += 1
        return z3.BitVec('v%d_%d' % (self.free, self.tick), width)

    def pin(self, tick, k):
        if (tick, k) not in self.pins:
            self.pins[tick, k] = z3.BitVec('p%d_%d' % (tick, k), 1)
        return self.pins[tick, k]

    def need_pin(self, tick, k, level):
        v = self.pins.get((tick, k))
        if v is None:
            self.pins[tick, k] = level
        elif const(v):
            if v != level:
                raise Impossible()
        else:
            self.need(v == level)

    def need(self, c):
        if isinstance(c, bool):
            if not c:
                raise Impossible()
            return
        c = z3.simplify(c)
        if z3.is_true(c):
            return
        if z3.is_false(c):
            raise Impossible()
        self.cons.append(c)

    def sample(self):
        ks = [self.pin(self.tick, k) for k in range(8)]
        if all(const(k) for k in ks):
            return sum(v << i for i, v in enumerate(ks))
        return simp(z3.Concat(*[bv(k, 1) for k in reversed(ks)]))

    # one instruction, towards the next address `to`

    def step(self, to, c, ticks, info):
        d = self.ex.ins[self.pc]
        n, pc, cfg = d['name'], self.pc, self.cfg
        nxt = self.ex.advance(pc)
        wait = info.wait
        # A falling edge at the very first tick needs a tick before it: the engine waits for one.
        if n == 'wait' and not self.tick and isa.WAIT_SRCS[d['src']] == 'edge' and not d['pol'] and not wait.endswith('!'):
            self.pins[0, d['arg'] & 7] = 1
            self.tick = 1
        end = self.tick + c
        if n in ('jmp', 'call', 'ret'):
            self.flow(d, n, to, nxt, c)
        elif n == 'wait':
            self.wait(d, bool(wait) and wait.endswith('!'), c)
        elif n == 'set':
            if d['dst'] == 2:
                self.x = d['imm']
            elif d['dst'] == 3:
                self.y = d['imm']
        elif n == 'pull':
            if info.miss:
                self.osrn = 0
                self.takes += 1
                self.words.append(None)
            else:
                self.pull()
        elif n == 'push':
            self.isr = self.isrn = 0
            self.gives += 1
        elif n == 'out':
            self.out(d, to, info)
        elif n == 'in':
            self.shift_in(d, info)
        elif n == 'mov':
            self.mov(d, to)
        elif n in ('ld', 'st'):
            self.memory(d, n, to)
        elif n in isa.ALU_OPS:
            self.alu(d, n)
        elif n == 'evt' and d['action'] < 2:
            self.flags.append((self.tick, 'evt', d['mask'] if d['action'] == 0 else -d['mask']))
        if info.take:
            self.took.append(end)
        if info.give:
            self.gave.append(end)
        self.pc = to
        self.tick = self.tick + ticks
        return end

    def flow(self, d, n, to, nxt, c):
        cond = isa.CONDS[d['cond']]
        target = d['addr'] if n != 'ret' else (self.stack[-1] if self.stack else None)
        taken = to == target if cond == 'always' or target != nxt else None
        bare = cond.strip('!')
        if cond != 'always':
            want = taken if cond[0] != '!' else not taken
            if bare in ('x', 'y'):
                v = getattr(self, bare)
                self.need(v == 0 if taken else v != 0)
            elif cond in ('x--', 'y--'):
                r = cond[0]
                v = getattr(self, r)
                if d['addr'] == self.pc and n == 'jmp' and c:
                    setattr(self, r, 0xFFFF)
                else:
                    if taken is not None:
                        self.need(v != 0 if taken else v == 0)
                    setattr(self, r, op2(lambda a, b: a - b, v, 1, 16))
            elif cond == 'x!=y':
                a, b = bv(self.x, 16), bv(self.y, 16)
                self.need(a != b if taken else a == b)
            elif bare == 'osre':
                self.need((self.osrn == 0) == want)
            elif bare in 'zct':
                self.need(getattr(self, bare) == int(want))
            elif bare == 'pin':
                self.need_pin(self.tick, d['idx'], int(want))
            elif bare == 'flag':
                self.flags.append((self.tick, d['idx'], int(want)))
            elif bare == 'lane':
                self.lanes.append((self.tick, d['idx'], int(want)))
            else:
                self.need(bare == 'txe' or not want or self.gives > 1)      # full needs two words
                self.fifo.append((self.tick, bare, int(want)))
        if n == 'call' and taken:
            self.stack = self.stack + (nxt,)
        if n == 'ret' and taken:
            self.stack = self.stack[:-1]

    def wait(self, d, late, c):
        src, pol, k = isa.WAIT_SRCS[d['src']], d['pol'], d['arg'] & 7
        if d['tmo_en']:
            self.t = int(late)
        if src == 'ticks':
            if not const(self.x):
                self.need(self.x == 0)
            return
        t = self.tick
        span = range(t, t + c + 1)
        if not late and src in ('pin', 'edge', 'flag'):
            self.stops.append((t, self.pc, src, k, pol))
        if late and not const(self.tmo):
            self.need(self.tmo == 0)
        if src == 'pin':
            for u in span:
                self.need_pin(u, k, pol ^ late)
        elif src == 'edge':
            if late:
                for u in span:
                    self.need_pin(u, k, 1 - pol)
            else:
                self.need_pin(t, k, pol)
                if t:
                    self.need_pin(t - 1, k, 1 - pol)
        elif src == 'pattern':
            x = bv(self.x, 16)
            m, v = z3.Extract(15, 8, x), z3.Extract(7, 0, x)
            s = bv(self.sample(), 8)
            hold = (s & m) == v
            self.need(hold == bool(pol ^ late))
            for u in span:
                for q in range(8):
                    if (u, q) not in self.pins:
                        self.pins[u, q] = self.pins[t, q]
                    elif u != t:
                        self.need(bv(self.pins[u, q], 1) == bv(self.pins[t, q], 1))
        elif src == 'flag':
            for u in span:
                self.flags.append((u, k, pol ^ late))
            if d['arg'] >> 3 & 1:
                self.flags.append((t + c, 'evt', -(1 << k) if pol else 1 << k))
        else:
            for u in span:
                self.lanes.append((u, k, pol ^ late))

    def pull(self):
        n = self.cfg['pull_bits']
        w = z3.BitVec('w%d' % len(self.words), 32)
        self.words.append(w)
        self.takes += 1
        self.osr = w if self.cfg['out_right'] else shl(w, 32 - n, 32)
        self.osrn = n

    def out(self, d, to, info):
        n, dst = d['n'] or 32, isa.OUT_DSTS[d['dst']]
        if info.take:
            self.pull()
        if self.cfg['out_right']:
            b = fit(self.osr, 32, n) if n < 32 else self.osr
            b = fit(b, n, 32)
            self.osr = shr(self.osr, n, 32)
        else:
            b = shr(self.osr, 32 - n, 32)
            self.osr = shl(self.osr, n, 32)
        self.osrn = max(0, self.osrn - n)
        if dst in ('x', 'y'):
            setattr(self, dst, fit(b, 32, 16))
        elif dst == 'isr':
            self.isr, self.isrn = b, n
        elif dst == 'pc':
            self.need(bv(fit(b, 32, 10), 10) == to)

    def shift_in(self, d, info):
        n, src = d['n'] or 32, isa.IN_SRCS[d['src']]
        if src == 'pins':
            b, s = self.cfg['in_base'], self.sample()
            s = op2(lambda a, q: a | q, shr(s, b, 8), shl(s, 8 - b, 8), 8)
            v = fit(s, 8, 32)
        elif src in ('x', 'y'):
            v = fit(getattr(self, src), 16, 32)
        elif src == 'null':
            v = 0
        elif src == 'osr':
            v = self.osr
        else:
            v = self.var(32)
            self.asked.append((self.tick, src, v))
        v = fit(fit(v, 32, n), n, 32) if n < 32 else v
        if self.cfg['in_right']:
            self.isr = op2(lambda a, q: a | q, shr(self.isr, n, 32), shl(v, 32 - n, 32), 32)
        else:
            self.isr = op2(lambda a, q: a | q, shl(self.isr, n, 32), v, 32)
        self.isrn = min(32, self.isrn + n)
        if self.cfg['autopush']:
            self.need((self.isrn >= self.cfg['push_bits']) == info.give)
        if info.give:
            self.isr = self.isrn = 0
            self.gives += 1

    def mov(self, d, to):
        dst, src, op = isa.MOV_DSTS[d['dst']], isa.MOV_SRCS[d['src']], isa.MOV_OPS[d['op']]
        width = isa.MOV_DST_WIDTH[d['dst']]
        if src == 'pins':
            v, w = self.sample(), 8
        elif src in ('x', 'y'):
            v, w = getattr(self, src), 16
        elif src == 'null':
            v, w = 0, 32
        elif src in ('isr', 'osr'):
            v, w = getattr(self, src), 32
        elif src == 'status' and const(self.z) and const(self.c):
            v, w = z3.Concat(self.var(28), z3.BitVecVal(self.z | self.c << 1 | self.t << 2 | (self.osrn == 0) << 3, 4)), 32
        else:
            v, w = self.var(32), 32
        v = fit(v, w, width) if w != width else v
        if op == '~':
            v = ~v & (1 << width) - 1 if const(v) else simp(~v)
        elif op == '::':
            v = rev(v, width)
        if dst in ('x', 'y', 'tmo', 'isr', 'osr'):
            setattr(self, dst, v)
            if dst == 'isr':
                self.isrn = 0
            if dst == 'osr':
                self.osrn = 32
        elif dst == 'pc':
            self.need(bv(v, 10) == to)

    def memory(self, d, n, to):
        base, off = isa.MEM_BASES[d['base']], d['off']
        if base == 'abs':
            a = off
        else:
            a = op2(lambda p, q: p + q, fit(getattr(self, base), 16, 10), off, 10)
        if not const(a):
            s = z3.Solver()
            s.add(*self.cons)
            if s.check() != z3.sat:
                raise Impossible()
            # Any address will do that is not inside the program, if there is one.
            lo, hi = self.ex.base, self.ex.base + len(self.ex.words)
            want = z3.Or(z3.ULT(a, lo), z3.UGE(a, hi))
            if n == 'st' or base not in ('x', 'y') or self.ex.constants == set():
                if s.check(want) == z3.sat:
                    self.need(want)
                    s.add(want)
            s.check()
            pick = s.model().eval(a, model_completion=True).as_long()
            self.need(a == pick)
            a = pick
        reg = (isa.LD_REGS if n == 'ld' else isa.ST_REGS)[d['reg']]
        if n == 'st':
            v = {'x': lambda: fit(self.x, 16, 32), 'y': lambda: fit(self.y, 16, 32),
                 'xy': lambda: op2(lambda p, q: p | q, shl(fit(self.y, 16, 32), 16, 32), fit(self.x, 16, 32), 32),
                 'osr': lambda: self.osr, 'isr': lambda: self.isr,
                 'pins': lambda: fit(self.sample(), 8, 32), 'cycles': lambda: self.var(32)}[reg]()
            self.mem[a] = v
        if base != 'abs' and d['inc']:
            setattr(self, base, op2(lambda p, q: p + q, getattr(self, base), 1, 16))
        if n == 'st':
            return
        if a not in self.mem:
            i = a - self.ex.base
            if 0 <= i < len(self.ex.words) and a not in self.ex.shared:
                self.mem[a] = self.ex.words[i]
            else:
                self.mem[a] = self.first[a] = z3.BitVec('m%d' % a, 32)
        w = self.mem[a]
        if reg in ('x', 'xy'):
            self.x = fit(w, 32, 16)
        if reg == 'y':
            self.y = fit(w, 32, 16)
        if reg == 'xy':
            self.y = fit(shr(w, 16, 32), 32, 16)
        if reg in ('osr', 'isr'):
            setattr(self, reg, w)
            setattr(self, reg + 'n', 32)
        if reg == 'pc':
            self.need(bv(fit(w, 32, 10), 10) == to)

    def alu(self, d, n):
        r = 'xy'[d['dst']]
        a = getattr(self, r)
        b = getattr(self, 'xy'[d['imm'] & 1]) if d['src_kind'] else d['imm']
        if n in ('add', 'sub', 'cmp'):
            f = (lambda p, q: p + q) if n == 'add' else (lambda p, q: p - q)
            v = op2(f, a, b, 16)
            if const(a) and const(b):
                self.c = a + b >> 16 if n == 'add' else int(a >= b)
            elif n == 'add':
                self.c = simp(z3.Extract(16, 16, z3.ZeroExt(1, bv(a, 16)) + z3.ZeroExt(1, bv(b, 16))))
            else:
                self.c = simp(z3.If(z3.UGE(bv(a, 16), bv(b, 16)), z3.BitVecVal(1, 1), z3.BitVecVal(0, 1)))
        elif n in ('and', 'or', 'xor'):
            v = op2({'and': lambda p, q: p & q, 'or': lambda p, q: p | q, 'xor': lambda p, q: p ^ q}[n], a, b, 16)
        else:
            if not const(b):
                raise Impossible()
            h = b & 31
            v = shl(a, h, 16) if n == 'shl' else shr(a, h, 16)
            if h:
                at = 16 - h if n == 'shl' else h - 1
                self.c = 0 if h > 16 else fit(shr(a, at, 16), 16, 1)
        self.z = int(v == 0) if const(v) else simp(z3.If(v == 0, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1)))
        if n != 'cmp':
            setattr(self, r, v)


class Finder:
    """Searches the graph for real runs.

    A way starts at the completion of an instruction (`starts(i, info)`), may pass `middle`
    further ones of that kind, and ends at the issue of an instruction (`ends(i, info)`) at
    the address `dst`. `stops(i, info)` says what it may not pass on the way.
    """

    def __init__(self, ex, g):
        self.ex, self.g, self.n = ex, g, len(g.states)
        self.back = [[] for _ in range(self.n)]
        for i, row in enumerate(g.rows):
            for q, (j, c, ticks, info) in enumerate(row):
                if j is not None:
                    self.back[j].append((i, q))

    def deadline(self, table, src, dst):
        """From a take (or give) at src to the issue at dst, in the sense of format.md section 6."""
        pc = [s[PC] for s in self.g.states]
        if table == 'give2':
            passes, ends = (lambda i, f: f.give), (lambda i, f: f.give or f.check)
        else:
            passes, ends = (lambda i, f: f.take), (lambda i, f: f.ask)
        args = (lambda i, f: passes(i, f) and pc[i] == src), passes, ends, dst, 0 if table == 'take1' else 1
        return self.find(*args) or self.find(*args, greedy=True) or self.find(*args, listed=True) or \
            self.find(*args, listed=True, greedy=True)

    def answer(self, wait, edge):
        """From the completion of the wait at `wait` by its condition to the edge, with no other wait between."""
        pc = [s[PC] for s in self.g.states]
        dst, side = int(edge[:-1]), edge[-1] == 's'
        polls = self.polls
        blocked = lambda i, f: bool(f.wait) or str(pc[i]) in polls
        return self.find(lambda i, f: pc[i] == wait and (f.wait == str(wait) or not f.wait), blocked,
                         (lambda i, f: pc[i] == dst and f.side) if side else
                         (lambda i, f: pc[i] == dst and f.own and not blocked(i, f)), dst, 0)

    def distance(self, first, passes, ends, dst, last):
        dist, heap = {}, []
        for i, s in enumerate(self.g.states):
            if s[PC] == dst and any(ends(i, r[3]) for r in self.g.rows[i]):
                dist[i, last] = 0
                heap.append((0, i, last))
        done = set()
        while heap:
            v, j, layer = heapq.heappop(heap)
            if (j, layer) in done:
                continue
            done.add((j, layer))
            for i, q in self.back[j]:
                _, c, ticks, info = self.g.rows[i][q]
                steps = []
                if layer == 0:
                    steps = [(0, 1)]
                else:
                    p = passes(i, info)
                    if not p and not (layer == last and ends(i, info)):
                        steps.append((layer, ticks * BIG))
                    if p and layer > 1:
                        steps.append((layer - 1, ticks * BIG))
                    if layer == 1 and first(i, info):
                        steps.append((0, (ticks - c) * BIG))
                for nl, w in steps:
                    if v + w < dist.get((i, nl), 1 << 90):
                        dist[i, nl] = v + w
                        heapq.heappush(heap, (v + w, i, nl))
        return dist

    def find(self, first, passes, ends, dst, middle, budget=30000, tries=40, greedy=False, seconds=40, listed=False):
        """The run with the fewest ticks that z3 can fill: (Sym, ticks, marks, z3 model), or None.
        marks: (address, tick, layer) of every start and pass on the way.
        `greedy` takes the first run that it can fill, which need not be the one with the fewest ticks.
        `listed` starts at `first` in a state of the certificate, not at the start of the program."""
        last = middle + 1
        dist = self.distance(first, passes, ends, dst, last)
        if (0, 0) not in dist and not listed:
            return None
        solver = z3.Solver()
        solver.set('timeout', 3000)
        count = steps = 0
        fails = 0.0
        heap = [] if listed else [(dist[0, 0], 0, 0, 0, Sym(self.ex), 0, [])]
        if listed:
            for i, row in enumerate(self.g.rows):
                way = [(ticks - c) * BIG + dist[j, 1] for j, c, ticks, info in row if (j, 1) in dist and first(i, info)]
                if way:
                    heap.append((min(way), i, i, 0, None, 0, []))
            heap = [(w, n, i, 0, Sym(self.ex, self.g.states[i]), 0, []) for w, n, i, _, _, _, _ in heapq.nsmallest(12, heap)]
        until = time.monotonic() + seconds
        while heap and steps < budget and fails < tries and time.monotonic() < until:
            rank, _, i, layer, sym, run, marks = heapq.heappop(heap)
            steps += 1
            if layer == last and dist[i, layer] == 0:
                solver.reset()
                solver.add(*sym.cons)
                if solver.check() == z3.sat:
                    return sym, run, marks, solver.model()
                fails += 1
                continue
            options = []
            for j, c, ticks, info in self.g.rows[i]:
                if j is None:
                    continue
                p = passes(i, info)
                if layer == 0:
                    moves = [] if listed else [(0, 1, 0)]
                    if first(i, info):
                        moves.append((1, (ticks - c) * BIG, ticks - c))
                elif p:
                    moves = [(layer + 1, ticks * BIG, ticks)] if layer < last else []
                else:
                    moves = [(layer, ticks * BIG, ticks)] if not (layer == last and ends(i, info)) else []
                for nl, w, add in moves:
                    if (j, nl) in dist:
                        options.append((dist[j, nl] + w, j, nl, c, ticks, info, add))
            base = min((dist[j, nl] + add * BIG for _, j, nl, _, _, _, add in options), default=0) if listed and not layer else dist[i, layer]
            for h, j, nl, c, ticks, info, add in options:
                q = sym if len(options) == 1 else sym.copy()
                had = len(q.cons)
                try:
                    at = q.step(self.g.states[j][PC], c, ticks, info)
                except Impossible:
                    fails += 0.02
                    continue
                if len(q.cons) > had:
                    solver.reset()
                    solver.add(*q.cons)
                    if solver.check() == z3.unsat:
                        fails += 0.1
                        continue
                m = marks
                if nl != layer or layer and passes(i, info):
                    m = marks + [(self.g.states[i][PC], at, nl)]
                count += 1
                # The best way first. Of equal ones the one that is further on.
                heapq.heappush(heap, (h if greedy else rank + h - base, -count, j, nl, q, run + add, m))
        return None


def scenario(sym, model, seed=0xA5C3960F):
    """A found run as plain numbers. Bits that do not matter get a fixed pattern."""
    def val(v, width=32):
        if v is None or const(v):
            return v
        fill = z3.BitVecVal(seed & (1 << width) - 1, width)
        names = z3.z3util.get_vars(v)
        known = {d.name() for d in model.decls()}
        return model.eval(z3.substitute(v, *[(x, z3.BitVecVal(seed & (1 << x.size()) - 1, x.size()))
                                            for x in names if x.decl().name() not in known]) if names else fill,
                          model_completion=True).as_long()
    pins = {}
    for (t, k), v in sym.pins.items():
        pins.setdefault(t, {})[k] = val(v, 1)
    return {'start': sym.start and {k: v if isinstance(v, list) else val(v) for k, v in sym.start.items()},
            'ticks': sym.tick, 'words': [val(w) for w in sym.words],
            'pins': sorted((t, sorted(p.items())) for t, p in pins.items()),
            'flags': sym.flags, 'lanes': sym.lanes, 'fifo': sym.fifo,
            'asked': [(t, s, val(v)) for t, s, v in sym.asked], 'took': sym.took, 'gave': sym.gave, 'stops': sym.stops,
            'memory': sorted((a, val(v)) for a, v in sym.first.items())}
