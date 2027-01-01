"""Every state an engine can be in while it runs a program, and the times that follow.

The result is a certificate (format.md). The separate checker.py decides whether it is right.
Nothing here is trusted: a mistake in this file gives a certificate that the checker refuses.

Host words, pins, flags and lanes are unknown bits. A register that no later jump, wait or
address depends on is forgotten at once, so that the states stay few. If they are still too
many, the counter with the most values is forgotten too, and the times become ranges that
are wider than what the program really does (`widened` in the summary says so).
"""

import gzip
import hashlib
import heapq
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon import isa  # noqa: E402

M8, M16, M32 = 0xFF, 0xFFFF, 0xFFFFFFFF
LIMIT = 120000              # states, before a register is forgotten
SMALL = 30000               # and while registers are being forgotten
PC, XV, XK, YV, YK, OV, OK, ON, IV, IK, IN, Z, C, T, STACK, TV, TK, LSEL, PV, PK, EV, EK, CELLS = range(23)
REGS = {'x': XV, 'y': YV, 'osr': OV, 'isr': IV}
EXTERNAL = ('pin', 'flag', 'lane', 'txe', 'rxf')
ALL_LIVE = frozenset(('x', 'y', 'osr', 'osrn', 'isr', 'isrn', 'z', 'c', 't', 'tmo'))


class Open(Exception):
    """The program cannot be followed completely."""


# ------------------------------------------------------------------ bits

def tadd(av, ak, bv, bk):
    am, bm = ~ak & M16, ~bk & M16
    sm, sv = am + bm, av + bv
    mu = ((sm + sv) ^ sv) | am | bm
    return sv & ~mu & M16, ~mu & M16


def tsub(av, ak, bv, bk):
    am, bm = ~ak & M16, ~bk & M16
    dv = av - bv
    mu = ((dv + am) ^ (dv - bm)) | am | bm
    return dv & ~mu & M16, ~mu & M16


def meet(av, ak, bv, bk):
    """The bits known from either side, or None if they disagree."""
    if (av ^ bv) & ak & bk:
        return None
    return av | bv, ak | bk


def values(v, k, width):
    """All numbers that fit, lowest first."""
    free = [i for i in range(width) if not k >> i & 1]
    return [v | sum((c >> j & 1) << b for j, b in enumerate(free)) for c in range(1 << len(free))]


def count_unknown(k, width):
    return bin(~k & (1 << width) - 1).count('1')


def nonzero(v, k):
    """(possible, v, k) of a 16-bit register known not to be 0."""
    if k == M16:
        return v != 0, v, k
    free = ~k & M16
    if v == 0 and free & free - 1 == 0:
        return True, free, M16
    return True, v, k


def reverse(x, width):
    return int(format(x & (1 << width) - 1, '0%db' % width)[::-1], 2)


class Info:
    """What happens while an instruction runs, apart from its times."""
    __slots__ = ('side', 'wait', 'own', 'take', 'ask', 'give', 'check', 'append', 'miss')

    def __init__(self, side=False, wait=None, own=False, take=False, ask=False, give=False, check=False, append=None, miss=False):
        self.side, self.wait, self.own, self.take = side, wait, own, take
        self.ask, self.give, self.check, self.append, self.miss = ask, give, check, append, miss


class Explorer:
    def __init__(self, words, base, config, pads, constants=None, live_stores=True, limit=LIMIT, shared=(), cells=True):
        self.words, self.base, self.cfg, self.pads = list(words), base, dict(config), pads
        self.limit, self.live_stores = limit, live_stores
        self.shared = set(shared)   # words that somebody else writes
        self.ins = {base + i: isa.decode(w) for i, w in enumerate(words)}
        self.src_bits = sum({1 << p['src'] for p in pads if p['src'] is not None})
        self.oe_bits = sum({1 << p['oe'] for p in pads if p['oe'] is not None})
        self.stores = {a for a, d in self.ins.items() if not d['illegal'] and d['name'] == 'st'}
        self.widened = {}           # address: registers forgotten after this instruction
        self.loose = set()
        self.constants = constants
        put = {d['off'] for d in self.ins.values() if self.plain(d, 'st')}
        got = {d['off'] for d in self.ins.values() if self.plain(d, 'ld')}
        self.cells = sorted((put & got & set(self.ins)) - self.shared) if cells else []
        self.cell_at = {a: i for i, a in enumerate(self.cells)}

    @staticmethod
    def plain(d, name):
        return not d['illegal'] and d['name'] == name and isa.MEM_BASES[d['base']] == 'abs'

    # -------------------------------------------------------------- which registers matter

    def advance(self, pc):
        return self.cfg['wrap_bottom'] if pc == self.cfg['wrap_top'] else pc + 1 & 1023

    def liveness(self):
        returns = {self.advance(a) for a, d in self.ins.items() if d['name'] == 'call'}
        live = {a: frozenset() for a in self.ins}
        follow = {}
        for a, d in self.ins.items():
            n = d['name']
            f = {self.advance(a)}
            if n in ('jmp', 'call'):
                f = {d['addr']} | (f if d['cond'] else set())
            elif n == 'ret':
                f = set(returns) | (f if d['cond'] else set())
            elif n == 'halt' or d['illegal']:
                f = set()
            elif (n == 'out' and isa.OUT_DSTS[d['dst']] == 'pc' or n == 'mov' and isa.MOV_DSTS[d['dst']] == 'pc'
                  or n == 'ld' and isa.LD_REGS[d['reg']] == 'pc'):
                f = None                            # anywhere: everything matters
            follow[a] = f
        before = {}
        for a, f in follow.items():
            for b in f or ():
                before.setdefault(b, set()).add(a)
        todo = set(self.ins)
        while todo:
            a = todo.pop()
            f = follow[a]
            after = ALL_LIVE | {'c%d' % b for b in self.cells} if f is None else frozenset().union(*(live.get(b, frozenset()) for b in f)) if f else frozenset()
            new = self.uses(self.ins[a], after)
            if new != live[a]:
                live[a] = new
                todo |= before.get(a, set())
        return live

    def uses(self, d, after):
        """The registers that matter before an instruction, from those that matter after it."""
        if d['illegal']:
            return frozenset()
        n, s = d['name'], set(after)
        cfg = self.cfg
        if n in ('jmp', 'call', 'ret'):
            c = isa.CONDS[d['cond']].strip('!')
            if c in ('x', 'x--'):
                s.add('x')
            elif c in ('y', 'y--'):
                s.add('y')
            elif c == 'x!=y':
                s |= {'x', 'y'}
            elif c == 'osre':
                s.add('osrn')
            elif c in 'zct':
                s.add(c)
        elif n == 'wait':
            if d['tmo_en']:
                s.discard('t')
                s.add('tmo')
            if isa.WAIT_SRCS[d['src']] == 'ticks':
                s.add('x')
        elif n == 'set':
            s.discard({2: 'x', 3: 'y'}.get(d['dst']))
        elif n == 'out':
            dst = isa.OUT_DSTS[d['dst']]
            need = dst in s or dst == 'pc' or dst == 'pindirs'
            s.discard(dst)
            if dst == 'isr':
                s.discard('isrn')
            if need:
                s.add('osr')
            if cfg['autopull']:
                s.add('osrn')
        elif n == 'in':
            src = isa.IN_SRCS[d['src']]
            if 'isr' in s and src in ('x', 'y', 'osr'):
                s.add(src)
            if cfg['autopush']:
                s.add('isrn')
        elif n == 'mov':
            dst, src = isa.MOV_DSTS[d['dst']], isa.MOV_SRCS[d['src']]
            need = dst in s or dst == 'pc' or dst == 'pindirs'
            s.discard(dst)
            if dst in ('isr', 'osr'):
                s.discard(dst + 'n')
            if need and src in ('x', 'y', 'isr', 'osr'):
                s.add(src)
            if need and src == 'status':
                s |= {'z', 'c', 't', 'osrn'}
        elif n == 'pull':
            if d['block']:
                s -= {'osr', 'osrn'}
            else:
                s.discard('osrn')
        elif n == 'push':
            s -= {'isr', 'isrn'}
        elif n in isa.ALU_OPS:
            r = 'xy'[d['dst']]
            need = bool(s & {'z', 'c'}) or n != 'cmp' and r in s
            s.discard('z')
            if n in ('add', 'sub', 'cmp'):
                s.discard('c')
            if need:
                s.add(r)
                if d['src_kind']:
                    s.add('xy'[d['imm'] & 1])
        elif n in ('ld', 'st'):
            base = isa.MEM_BASES[d['base']]
            need = n == 'st' and self.live_stores
            if n == 'ld':
                reg = isa.LD_REGS[d['reg']]
                regs = {'x', 'y'} if reg == 'xy' else {reg}
                need = bool(regs & s) or reg == 'pc'
                need = need and (base == 'abs' or self.table(d))
                if need and self.plain(d, 'ld') and d['off'] in self.cell_at:
                    s.add('c%d' % d['off'])
                s -= regs
                if reg in ('osr', 'isr'):
                    s.discard(reg + 'n')
            if self.plain(d, 'st') and d['off'] in self.cell_at:
                name = 'c%d' % d['off']
                if name in s:
                    s |= {'xy': {'x', 'y'}, 'pins': set(), 'cycles': set()}.get(isa.ST_REGS[d['reg']], {isa.ST_REGS[d['reg']]})
                s.discard(name)
            if base != 'abs' and need:
                s.add(base)
        return frozenset(s)

    def table(self, d):
        """Whether an indexed LD can read data words of the program that nobody stores to."""
        return bool(self.constants)

    def project(self, s):
        """Forget what does not matter. s is a list."""
        live = self.live[s[PC]]
        if 'x' not in live:
            s[XV] = s[XK] = 0
        if 'y' not in live:
            s[YV] = s[YK] = 0
        if 'osr' not in live:
            s[OV] = s[OK] = 0
        if 'osrn' not in live:
            s[ON] = -1
        if 'isr' not in live:
            s[IV] = s[IK] = 0
        if 'isrn' not in live:
            s[IN] = -1
        if 'z' not in live:
            s[Z] = 2
        if 'c' not in live:
            s[C] = 2
        if 't' not in live:
            s[T] = 2
        if 'tmo' not in live:
            s[TV] = s[TK] = 0
        s[LSEL] = 2
        s[PV] &= self.src_bits
        s[PK] &= self.src_bits
        s[EV] &= self.oe_bits
        s[EK] &= self.oe_bits
        if self.cells:
            f = s[CELLS]
            s[CELLS] = tuple(f[q] if 'c%d' % self.cells[q >> 1] in live else 0 for q in range(len(f)))
        return tuple(s)

    # -------------------------------------------------------------- pins

    def level(self, p, pv, pk, ev, ek):
        """Level of a pad: 0, 1, 'z', 'v' for its fixed value, or None for unknown."""
        k, m = p['src'], p['oe']
        on = 1 if m is None else (ev >> m & 1 if ek >> m & 1 else None)
        val = 'v' if k is None else (pv >> k & 1 if pk >> k & 1 else None)
        if p['od']:
            if on == 0 or val == 1:
                return 'z'
            return 0 if on == 1 and val == 0 else None
        if on == 0:
            return 'z'
        return val if on == 1 else None

    def edge(self, s, t, outs, oes):
        """Whether a write to these bits of out and oe is an edge, between two states."""
        for p in self.pads:
            k, m = p['src'], p['oe']
            if (k is not None and outs >> k & 1) or (m is not None and oes >> m & 1):
                a = self.level(p, s[PV], s[PK], s[EV], s[EK])
                if a is None or a != self.level(p, t[PV], t[PK], t[EV], t[EK]):
                    return True
        return False

    # -------------------------------------------------------------- one instruction

    def outcomes(self, state):
        """[(next state as a list or None, c, ticks, Info)]"""
        pc = state[PC]
        d = self.ins.get(pc)
        if d is None:
            raise Open('runs into address %d, outside the program' % pc)
        if d['illegal']:
            return [(None, 0, 0, Info())]
        s = list(state)
        n, cfg, delay = d['name'], self.cfg, d['delay']
        side = False
        side_mask = 0
        if d['ss_en'] and cfg['side_count']:
            before = list(s)
            for i in range(cfg['side_count']):
                b = 1 << (cfg['side_base'] + i & 7)
                side_mask |= b
                s[PV] = s[PV] | b if d['ss'] >> i & 1 else s[PV] & ~b
                s[PK] |= b
            side = self.edge(before, s, side_mask, 0)
        res = []

        def go(t, c=0, ticks=None, target=None, **kw):
            t[PC] = self.advance(pc) if target is None else target
            for r in self.widened.get(pc, ()):
                if r in REGS:
                    t[REGS[r]] = t[REGS[r] + 1] = 0
                else:
                    self.set_cell(t, int(r[1:]), 0, 0)
            res.append((t, c, c + 1 + delay if ticks is None else ticks, Info(side=side, **kw)))

        def stop():
            res.append((None, 0, 0, Info(side=side)))

        key = str(pc)
        if n == 'nop' or n == 'evt':
            go(s)
        elif n == 'halt':
            stop()
        elif n in ('jmp', 'call', 'ret'):
            self.flow(s, d, n, go, stop, state)
        elif n == 'wait':
            self.wait(s, d, go, key)
        elif n == 'set':
            if d['dst'] >= 2:
                i = XV if d['dst'] == 2 else YV
                s[i], s[i + 1] = d['imm'], M16
                go(s)
            else:
                t, own = self.write(s, d['dst'] == 0, d['imm'] >> 8, d['imm'] & 255, 255, side_mask)
                go(t, own=own)
        elif n == 'pull':
            self.pull(s)
            if d['block']:
                go(s, wait=key, take=True, ask=True)
            else:
                t = list(state)
                t[PV], t[PK] = s[PV], s[PK]
                t[ON] = 0
                go(s, take=True, ask=True)
                go(t, take=True, ask=True, miss=True)
        elif n == 'push':
            s[IV], s[IK], s[IN] = 0, M32, 0
            go(s, wait=key if d['block'] else None, give=True)
        elif n == 'out':
            if cfg['autopull'] and s[ON] <= 0:
                if s[ON] < 0:
                    self.out(list(s), d, side_mask, go, None, False)
                self.pull(s)
                self.out(s, d, side_mask, go, key, True)
            else:
                self.out(s, d, side_mask, go, None, False)
        elif n == 'in':
            self.shift_in(s, d, go, key)
        elif n == 'mov':
            self.mov(s, d, side_mask, go)
        elif n == 'lane':
            sub = isa.LANE_SUBS[d['sub']]
            if sub == 'crc emit':
                go(s, wait=key, append=0)
            else:
                go(s)
        elif n in ('ld', 'st'):
            self.memory(s, d, n, go)
        else:
            self.alu(s, d, n, go)
        return res

    def set_cell(self, s, a, v, k):
        q = 2 * self.cell_at[a]
        f = s[CELLS]
        s[CELLS] = f[:q] + (v & k, k) + f[q + 2:]

    def pull(self, s):
        n = self.cfg['pull_bits']
        s[OV], s[ON] = 0, n
        s[OK] = 0 if self.cfg['out_right'] else (1 << 32 - n) - 1

    def write(self, s, outs, mask, v, k, side_mask):
        """Write bits v (known: k) under mask. Returns (state, is it an edge)."""
        t = list(s)
        if outs:
            mask &= ~side_mask
            t[PV] = t[PV] & ~mask | v & k & mask
            t[PK] = t[PK] & ~mask | k & mask
            return t, self.edge(s, t, mask, 0)
        t[EV] = t[EV] & ~mask | v & k & mask
        t[EK] = t[EK] & ~mask | k & mask
        return t, self.edge(s, t, 0, mask)

    def flow(self, s, d, n, go, stop, state):
        cond = isa.CONDS[d['cond']]
        cases = []                      # (taken, state)
        bare = cond.strip('!')
        i = YV if cond in ('!y', 'y--') else XV
        info = {}
        if cond == 'always':
            cases = [(True, s)]
        elif cond in ('!x', '!y', 'x--', 'y--'):
            v, k = s[i], s[i + 1]
            down = cond[-1] == '-'
            if down and n == 'jmp' and d['addr'] == s[PC] and k == M16:
                t = list(s)
                t[i] = M16
                turn = 1 + d['delay']
                go(t, c=v * turn, ticks=(v + 1) * turn)
                return
            if v == 0:                  # may be 0
                t = list(s)
                t[i], t[i + 1] = (M16 if down else 0), M16
                cases.append((not down, t))
            can, v, k = nonzero(v, k)
            if can:
                t = list(s)
                t[i], t[i + 1] = tsub(v, k, 1, M16) if down else (v, k)
                cases.append((down, t))
        elif cond == 'x!=y':
            both = meet(s[XV], s[XK], s[YV], s[YK])
            if both is None:
                cases = [(True, s)]
            else:
                if not (s[XK] == M16 == s[YK]):
                    cases.append((True, list(s)))
                t = list(s)
                t[XV], t[XK] = t[YV], t[YK] = both
                cases.append((False, t))
        elif bare == 'osre':
            if s[ON] == 0:
                cases = [(cond == 'osre', s)]
            elif s[ON] > 0:
                cases = [(cond != 'osre', s)]
            else:
                t = list(s)
                t[ON] = 0
                cases = [(cond == 'osre', t), (cond != 'osre', list(s))]
        elif bare in ('z', 'c', 't'):
            f = {'z': Z, 'c': C, 't': T}[bare]
            for val in ((0, 1) if s[f] == 2 else (s[f],)):
                t = list(s)
                t[f] = val
                cases.append(((val == 1) == (cond[0] != '!'), t))
        else:
            cases = [(True, list(s)), (False, list(s))]
            info = {'ask': bare == 'txe', 'check': bare == 'rxf'}
        for taken, t in cases:
            if not taken:
                go(t, **info)
            elif n == 'jmp':
                go(t, target=d['addr'], **info)
            elif n == 'call':
                if len(t[STACK]) == 2:
                    stop()
                else:
                    t[STACK] = t[STACK] + (self.advance(t[PC]),)
                    go(t, target=d['addr'], **info)
            elif not t[STACK]:
                stop()
            else:
                target = t[STACK][-1]
                t[STACK] = t[STACK][:-1]
                go(t, target=target, **info)

    def wait(self, s, d, go, key):
        timed = d['tmo_en']
        if isa.WAIT_SRCS[d['src']] == 'ticks' and s[XK] == M16 and (not timed or s[TK] == M16):
            late = timed and s[XV] > s[TV]
            if timed:
                s[T] = int(late)
            go(s, c=s[TV] if late else s[XV])
        elif timed:
            t = list(s)
            s[T], t[T] = 0, 1
            go(s, wait=key)
            go(t, c=s[TV] if s[TK] == M16 else 0, wait=key + '!')
        else:
            go(s, wait=key)

    def out(self, s, d, side_mask, go, wait, take):
        n, dst = d['n'] or 32, isa.OUT_DSTS[d['dst']]
        m = (1 << n) - 1
        if self.cfg['out_right']:
            v, k = s[OV] & m, s[OK] & m
            s[OV], s[OK] = s[OV] >> n, s[OK] >> n | M32 & ~(M32 >> n)
        else:
            v, k = s[OV] >> 32 - n, s[OK] >> 32 - n
            s[OV], s[OK] = s[OV] << n & M32, s[OK] << n & M32 | m
        k |= M32 & ~m
        if s[ON] >= 0:
            s[ON] = max(0, s[ON] - n)
        kw = dict(wait=wait, take=take, ask=take)
        if dst in ('pins', 'pindirs'):
            b, mask, vv, kk = self.cfg['out_base'], 0, 0, 0
            for i in range(min(n, 8)):
                p = b + i & 7
                mask |= 1 << p
                vv |= (v >> i & 1) << p
                kk |= (k >> i & 1) << p
            t, own = self.write(s, dst == 'pins', mask, vv, kk, side_mask)
            go(t, own=own, **kw)
        elif dst in ('x', 'y'):
            i = XV if dst == 'x' else YV
            s[i], s[i + 1] = v & M16, k & M16
            go(s, **kw)
        elif dst == 'null':
            go(s, **kw)
        elif dst == 'isr':
            s[IV], s[IK], s[IN] = v, k, n
            go(s, **kw)
        elif dst == 'pc':
            self.jump(s, v, k, go, **kw)
        else:
            kw['wait'] = str(s[PC])
            go(s, append=n, **kw)

    def jump(self, s, v, k, go, **kw):
        v, k = v & 1023, k & 1023
        if count_unknown(k, 10) > 8:
            raise Open('address %d jumps to an address that is not known' % s[PC])
        for a in values(v, k, 10):
            go(list(s), target=a, **kw)

    def shift_in(self, s, d, go, key):
        n, src = d['n'] or 32, isa.IN_SRCS[d['src']]
        v, k = self.source(s, src)
        m = (1 << n) - 1
        v, k = v & m, k & m
        if self.cfg['in_right']:
            s[IV], s[IK] = s[IV] >> n | v << 32 - n, s[IK] >> n | k << 32 - n
        else:
            s[IV], s[IK] = s[IV] << n & M32 | v, s[IK] << n & M32 | k
        known = s[IN] >= 0
        count = min(32, s[IN] + n) if known else -1
        lane = key if src == 'lane' else None
        s[IN] = count
        if self.cfg['autopush'] and (not known or count >= self.cfg['push_bits']):
            t = list(s)
            t[IV], t[IK], t[IN] = 0, M32, 0
            go(t, wait=key, give=True)
            if known:
                return
        go(s, wait=lane)

    def source(self, s, src):
        if src == 'x':
            return s[XV], s[XK] | 0xFFFF0000
        if src == 'y':
            return s[YV], s[YK] | 0xFFFF0000
        if src == 'null':
            return 0, M32
        if src == 'isr':
            return s[IV], s[IK]
        if src == 'osr':
            return s[OV], s[OK]
        if src == 'status':
            v = k = 0
            for i, f in enumerate((Z, C, T)):
                if s[f] != 2:
                    v, k = v | s[f] << i, k | 1 << i
            if s[ON] >= 0:
                v, k = v | (s[ON] == 0) << 3, k | 8
            return v, k | 0xFFFF0000      # isa.md does not say what bits 6 and 7 read
        return (0, M32 & ~M8) if src == 'pins' else (0, 0)

    def mov(self, s, d, side_mask, go):
        dst, src, op = isa.MOV_DSTS[d['dst']], isa.MOV_SRCS[d['src']], isa.MOV_OPS[d['op']]
        v, k = self.source(s, 'pins' if src == 'lane' else src)
        width = isa.MOV_DST_WIDTH[d['dst']]
        m = (1 << width) - 1
        v, k = v & m, k & m
        if op == '~':
            v = ~v & k
        elif op == '::':
            v, k = reverse(v, width), reverse(k, width)
        if dst in ('pins', 'pindirs'):
            t, own = self.write(s, dst == 'pins', 255, v, k, side_mask)
            go(t, own=own)
            return
        if dst == 'pc':
            self.jump(s, v, k, go)
            return
        if dst == 'lsel':
            s[LSEL] = v & 1 if k & 1 else 2
        else:
            i = {'x': XV, 'y': YV, 'isr': IV, 'osr': OV, 'tmo': TV}[dst]
            s[i], s[i + 1] = v, k
            if dst == 'isr':
                s[IN] = 0
            if dst == 'osr':
                s[ON] = 32
        go(s)

    def memory(self, s, d, n, go):
        pc, base, off = s[PC], isa.MEM_BASES[d['base']], d['off']
        i = {'abs': None, 'x': XV, 'y': YV}[base]
        reg = (isa.LD_REGS if n == 'ld' else isa.ST_REGS)[d['reg']]
        if i is None:
            cases = [(None, off)]
        elif count_unknown(s[i + 1], 16) <= 8:
            cases = [(r, r + off & 1023) for r in values(s[i], s[i + 1], 16)]
        else:
            cases = None
        if n == 'st':
            if cases is None or any(a in self.fixed for _, a in cases):
                self.loose.add(pc)
            hit = [a for _, a in cases or () if a in self.cell_at]
            if hit and len(cases) == 1:
                if reg == 'xy':
                    v, k = s[YV] << 16 | s[XV], s[YK] << 16 | s[XK]
                else:
                    v, k = self.source(s, reg)
                self.set_cell(s, hit[0], v, k)
            elif pc not in self.loose:
                for a in hit:
                    self.set_cell(s, a, 0, 0)
            if i is not None and d['inc']:
                s[i], s[i + 1] = tadd(s[i], s[i + 1], 1, M16)
            go(s, c=1)
            return
        if cases is None or any(a not in self.constants and a not in self.cell_at for _, a in cases):
            if reg == 'pc':
                raise Open('address %d jumps through a table with an unknown index' % pc)
            cases = [None]
        for case in cases:
            t = list(s)
            w = k = 0
            if case is not None:
                r, a = case
                w, k = self.words[a - self.base], M32
                if a in self.cell_at:
                    w, k = s[CELLS][2 * self.cell_at[a]:][:2]
                if i is not None:
                    t[i], t[i + 1] = r, M16
            if i is not None and d['inc']:
                t[i], t[i + 1] = tadd(t[i], t[i + 1], 1, M16)
            if reg == 'pc':
                self.jump(t, w, k, go, c=1)
                continue
            if reg in ('x', 'xy'):
                t[XV], t[XK] = w & M16, k & M16
            if reg == 'y':
                t[YV], t[YK] = w & M16, k & M16
            if reg == 'xy':
                t[YV], t[YK] = w >> 16, k >> 16
            if reg == 'osr':
                t[OV], t[OK], t[ON] = w, k, 32
            if reg == 'isr':
                t[IV], t[IK], t[IN] = w, k, 32
            go(t, c=1)

    def alu(self, s, d, n, go):
        i = YV if d['dst'] else XV
        same = False
        if d['src_kind']:
            j = YV if d['imm'] & 1 else XV
            bv, bk, same = s[j], s[j + 1], j == i
        else:
            j, bv, bk = None, d['imm'], M16
        av, ak = s[i], s[i + 1]
        c = s[C]
        amax, bmax = av | ~ak & M16, bv | ~bk & M16
        if n == 'add':
            v, k = tadd(av, ak, bv, bk)
            c = 1 if av + bv > M16 else 0 if amax + bmax <= M16 else 2
        elif n in ('sub', 'cmp'):
            v, k = tsub(av, ak, bv, bk)
            c = 1 if av >= bmax else 0 if amax < bv else 2
        elif n == 'and':
            zero = ~av & ak | ~bv & bk
            v = av & bv
            k = (v | zero) & M16
        elif n == 'or':
            v = av | bv
            k = (v | ak & bk) & M16
        elif n == 'xor':
            k = ak & bk
            v = (av ^ bv) & k
        elif bk & 31 != 31:
            v, k, c = 0, 0, 2
        else:
            h = bv & 31
            if n == 'shl':
                v, k = av << h & M16, (ak << h | (1 << h) - 1) & M16
                if h:
                    c = (av >> 16 - h & 1 if ak >> 16 - h & 1 else 2) if h <= 16 else 0
            else:
                v, k = av >> h, ak >> h | M16 & ~(M16 >> h)
                if h:
                    c = (av >> h - 1 & 1 if ak >> h - 1 & 1 else 2) if h <= 16 else 0
        s[C] = c
        if v:
            zs = (0,)
        elif k == M16:
            zs = (1,)
        else:
            zs = (1, 0)
        for z in zs:
            t = list(s)
            t[Z] = z
            if z == 1 and n in ('sub', 'cmp') and not same:
                both = meet(av, ak, bv, bk)
                if both is None:
                    continue
                t[i], t[i + 1] = both
                if j is not None:
                    t[j], t[j + 1] = both
            if n != 'cmp':
                t[i], t[i + 1] = (0, M16) if z == 1 else (v, k)
            go(t)

    # -------------------------------------------------------------- all states

    def run(self):
        """Explores. Forgets registers until the states fit under the limit."""
        if self.constants is None:
            self.constants = set(self.ins)
        self.constants -= self.shared | set(self.cells) | {d['off'] for d in self.ins.values() if self.plain(d, 'st')}
        code = set()
        while True:
            self.fixed = code | self.constants
            self.live = self.liveness()
            self.loose = set()
            try:
                self.explore()
            except TooMany as e:
                if not self.widen():
                    raise Open('more than %d states' % self.limit) from e
                self.limit = min(self.limit, SMALL)
                continue
            code = {s[PC] for s in self.states}
            # Data words that the program stores to are variables. Found while exploring.
            hit = self.stored()
            if hit & self.constants:
                self.constants -= hit
                continue
            if self.fixed != code | self.constants:
                continue
            break
        used = set()
        for s in self.states:
            d = self.ins[s[PC]]
            if d['name'] == 'ld':
                used |= self.reads(s, d)
        self.constants &= used
        return self

    def reads(self, s, d):
        i = {'abs': None, 'x': XV, 'y': YV}[isa.MEM_BASES[d['base']]]
        if i is None:
            return {d['off']}
        if count_unknown(s[i + 1], 16) > 8:
            return set()
        return {r + d['off'] & 1023 for r in values(s[i], s[i + 1], 16)}

    def stored(self):
        """Addresses inside the program that a store with a known target can hit."""
        hit = set()
        for s in self.states:
            d = self.ins[s[PC]]
            if d['name'] == 'st' and not d['illegal']:
                hit |= self.reads(s, d)
        return hit

    def explore(self):
        start = [self.cfg['entry']] + [0, M16] * 2 + [0, M32, 0] * 2 + [0, 0, 0, (), 0, M16, 0, 0, M8, 0, M8]
        start.append(tuple(v for a in self.cells for v in (self.words[a - self.base], M32)))
        if start[PC] not in self.ins:
            raise Open('the entry is outside the program')
        first = self.project(start)
        index, states, outs = {first: 0}, [first], []
        i = 0
        while i < len(states):
            row = []
            for t, c, ticks, info in self.outcomes(states[i]):
                j = None
                if t is not None:
                    if t[PC] not in self.live:
                        raise Open('runs into address %d, outside the program' % t[PC])
                    exact = tuple(t)
                    p = self.project(t)
                    j = index.get(p)
                    if j is None:
                        j = index[p] = len(states)
                        states.append(p)
                        if j > self.limit:
                            self.states = states
                            raise TooMany()
                    row.append((exact, j, c, ticks, info))
                else:
                    row.append((None, None, c, ticks, info))
            outs.append(row)
            i += 1
        self.states, self.outs = states, outs

    def written(self, d):
        """Registers and cells that an instruction changes, and whether it only counts."""
        n = d['name']
        if n in ('jmp', 'call', 'ret'):
            c = isa.CONDS[d['cond']]
            return ((c[0],), True) if c in ('x--', 'y--') else ((), False)
        if n in isa.ALU_OPS and n != 'cmp':
            return ('xy'[d['dst']],), n in ('add', 'sub') and not d['src_kind']
        if n == 'in':
            return ('isr',), False
        if n == 'out':
            return ('osr', isa.OUT_DSTS[d['dst']]), False
        if n == 'mov':
            return (isa.MOV_DSTS[d['dst']],), False
        if n in ('ld', 'st'):
            w = []
            if d['inc'] and d['base']:
                w.append(isa.MEM_BASES[d['base']])
            if self.plain(d, 'st') and d['off'] in self.cell_at:
                w.append('c%d' % d['off'])
            return w, n == 'st'
        return (), False

    def widen(self):
        """Forget the register that takes the most values, a counter last. False if there is none left."""
        seen = {}
        for s in self.states[:20000]:
            d = self.ins[s[PC]]
            if d['illegal']:
                continue
            regs, counts = self.written(d)
            regs = [q for q in regs if (q in REGS or q[0] == 'c' and q[1:].isdigit())
                    and q not in self.widened.get(s[PC], ())]
            if not regs:
                continue
            for t, _, _, _ in self.outcomes(s):
                if t is None:
                    continue
                t = self.project(t)
                for q in regs:
                    if q in REGS:
                        v = t[REGS[q]], t[REGS[q] + 1]
                    else:
                        v = t[CELLS][2 * self.cell_at[int(q[1:])]:][:2]
                    seen.setdefault((s[PC], q, counts), set()).add(v)
        best = max(seen, key=lambda k: len(seen[k]) / (4 if k[2] else 1), default=None)
        if best is None or len(seen[best]) < 4:
            return False
        self.widened.setdefault(best[0], set()).add(best[1])
        return True


class TooMany(Exception):
    pass


# ------------------------------------------------------------------ the graph and its times

def fits(a, b):
    """Whether two states have an engine state in common (format.md section 3, rule 2)."""
    if a[STACK] != b[STACK]:
        return False
    for i in (XV, YV, OV, IV, TV, PV, EV):
        if (a[i] ^ b[i]) & a[i + 1] & b[i + 1]:
            return False
    p, q = a[CELLS], b[CELLS]
    for i in range(0, len(p), 2):
        if (p[i] ^ q[i]) & p[i + 1] & q[i + 1]:
            return False
    for i in (ON, IN):
        if a[i] != b[i] and a[i] >= 0 and b[i] >= 0:
            return False
    for i in (Z, C, T, LSEL):
        if a[i] != b[i] and a[i] != 2 and b[i] != 2:
            return False
    return True


class Graph:
    """Transitions (i, j, c, ticks, info), with every j that the cover rule allows."""

    def __init__(self, states, outs):
        self.states = states
        self.next = []
        self.rows = rows = []
        for row in outs:
            js = sorted({j for _, j, _, _, _ in row if j is not None})
            self.next.append(js)
            new = []
            for exact, j, c, ticks, info in row:
                if exact is None:
                    new.append((None, c, ticks, info))
                    continue
                new.append((j, c, ticks, info))
                for q in js:
                    if q != j and states[q][PC] == exact[PC] and fits(exact, states[q]):
                        new.append((q, c, ticks, info))
            rows.append(new)


def components(n, follow):
    """Tarjan without recursion. Returns (component of each node, in reverse topological order)."""
    comp, low, num = [-1] * n, [0] * n, [-1] * n
    stack, count, clock = [], 0, 0
    for root in range(n):
        if num[root] >= 0:
            continue
        num[root] = low[root] = clock
        clock += 1
        stack.append(root)
        work = [(root, iter(follow[root]))]
        while work:
            v, it = work[-1]
            for w in it:
                if num[w] < 0:
                    num[w] = low[w] = clock
                    clock += 1
                    stack.append(w)
                    work.append((w, iter(follow[w])))
                    break
                if comp[w] < 0:
                    low[v] = min(low[v], num[w])
            else:
                work.pop()
                if work:
                    u = work[-1][0]
                    low[u] = min(low[u], low[v])
                if low[v] == num[v]:
                    while True:
                        w = stack.pop()
                        comp[w] = count
                        if w == v:
                            break
                    count += 1
    return comp, count


def cyclic(comp, count, follow):
    size, loop = [0] * count, [False] * count
    for c in comp:
        size[c] += 1
    for v, f in enumerate(follow):
        if any(w == v for w in f):
            loop[comp[v]] = True
    return [loop[c] or size[c] > 1 for c in range(count)]


def find_polls(g, ins):
    polls = {}
    n = len(g.states)
    bare = {}
    for a, d in ins.items():
        if not d['illegal'] and d['name'] in ('jmp', 'call', 'ret'):
            c = isa.CONDS[d['cond']].strip('!')
            bare[a] = c if c in EXTERNAL else None
    for phase in (1, 2):
        quiet = [[] for _ in range(n)]
        for i, row in enumerate(g.rows):
            if str(g.states[i][PC]) in polls:
                continue
            for j, c, ticks, info in row:
                if j is not None and not (info.side or info.own or info.wait):
                    quiet[i].append(j)
        comp, count = components(n, quiet)
        cyc = cyclic(comp, count, quiet)
        found, parts = {}, {}
        for i in range(n):
            if cyc[comp[i]]:
                parts.setdefault(comp[i], []).append(i)
        for part, members in parts.items():
            kind = 'memory' if any(ins[g.states[i][PC]]['name'] == 'ld' for i in members) else 'data'
            for i in members:
                a = g.states[i][PC]
                inside = any(comp[j] == part for j in quiet[i])
                if not inside:
                    continue
                if phase == 1:
                    if bare.get(a):
                        found[a] = bare[a]
                elif len({j for j, _, _, _ in g.rows[i] if j is not None}) > 1:
                    if found.get(a) != 'data':
                        found[a] = kind if a not in found else ('data' if kind == 'data' else found[a])
        # period: longest way from a poll to the next poll inside its part
        period = {a: None for a in found}
        at = [g.states[i][PC] in found and cyc[comp[i]] for i in range(n)]
        memo = {}

        def longest(i):
            """Longest way from the issue at i to the issue of a poll, inside the part."""
            stack = [i]
            while stack:
                v = stack[-1]
                if v in memo:
                    stack.pop()
                    continue
                if at[v]:
                    memo[v] = 0
                    stack.pop()
                    continue
                need = [j for j in quiet[v] if comp[j] == comp[v] and j not in memo]
                if need:
                    stack.extend(need)
                    continue
                best = None
                for j, c, ticks, info in g.rows[v]:
                    if j is None or info.side or info.own or info.wait or comp[j] != comp[v]:
                        continue
                    if memo[j] is not None:
                        best = max(best or 0, memo[j] + ticks)
                memo[v] = best
                stack.pop()
            return memo[i]
        # A cycle without a poll in a part that has polls: there is no longest way.
        sub = [[j for j in quiet[i] if comp[j] == comp[i] and not at[i]] if cyc[comp[i]] else [] for i in range(n)]
        comp2, count2 = components(n, sub)
        cyc2 = cyclic(comp2, count2, sub)
        endless = {comp[i] for i in range(n) if cyc2[comp2[i]]}
        for part, members in parts.items():
            for i in members:
                if not at[i]:
                    continue
                a = g.states[i][PC]
                for j, c, ticks, info in g.rows[i]:
                    if j is None or comp[j] != part or info.side or info.own or info.wait:
                        continue
                    if part in endless:
                        break
                    w = longest(j)
                    if w is not None:
                        period[a] = max(period[a] or 0, w + ticks - c)
        for a, kind in found.items():
            polls[str(a)] = [kind, period[a]]
    return polls


class Times:
    def __init__(self, g, ins, polls, div):
        self.g, self.ins, self.polls, self.div = g, ins, polls, max(div, 256)
        self.n = len(g.states)
        self.pcs = [s[PC] for s in g.states]
        # The same rows, with polls as waits.
        self.rows = [[(j, c, ticks, info, info.wait or (str(pc) if str(pc) in polls else None))
                      for j, c, ticks, info in row] for pc, row in zip(self.pcs, g.rows)]

    def order(self, blocked):
        """Topological order of the transitions that are not blocked, and which states a cycle reaches."""
        follow = [[j for j, c, ticks, info, w in row if j is not None and not blocked(info, w)] for row in self.rows]
        comp, count = components(self.n, follow)
        cyc = cyclic(comp, count, follow)
        return follow, comp, [cyc[c] for c in comp]

    def since(self, last):
        """since_wait (last = False) or since_last (True), and arrive with the first."""
        if last:
            blocked = lambda info, w: w or info.side or info.own
        else:
            blocked = lambda info, w: w
        follow, comp, cyc = self.order(blocked)
        seeds = {}                              # source: {state: [min, max]}
        table, arrive = {}, {}

        def note(t, a, b, lo, hi):
            r = t.setdefault(a, {}).get(b)
            if r is None:
                t[a][b] = [lo, hi]
            else:
                r[0] = min(r[0], lo)
                r[1] = None if r[1] is None or hi is None else max(r[1], hi)

        def seed(src, j, t):
            r = seeds.setdefault(src, {}).get(j)
            if r is None:
                seeds[src][j] = [t, t]
            else:
                r[0], r[1] = min(r[0], t), max(r[1], t)
        seed('start', 0, 0)
        for i, row in enumerate(self.rows):
            a = self.pcs[i]
            for j, c, ticks, info, w in row:
                src, at = None, 0
                if last and info.side:
                    src, at = '%ds' % a, 0
                if w:
                    src, at = w, c
                if info.own:
                    if src is not None:
                        note(table, '%do' % a, src, c - at, c - at)
                    if last:
                        src, at = '%do' % a, c
                if src is not None and j is not None:
                    seed(src, j, ticks - at)
        d = self.ins
        asks = {}
        for a, x in d.items():
            nm = x['name']
            asks[a] = not x['illegal'] and (nm in ('pull', 'push') and not x['block'] or nm in ('jmp', 'call', 'ret')
                                            and isa.CONDS[x['cond']] in ('txe', 'rxf'))
        for src, starts in seeds.items():
            lo = {j: r[0] for j, r in starts.items()}
            heap = [(v, j) for j, v in lo.items()]
            heapq.heapify(heap)
            done = set()
            while heap:
                v, i = heapq.heappop(heap)
                if i in done:
                    continue
                done.add(i)
                for j, c, ticks, info, w in self.rows[i]:
                    if j is not None and not blocked(info, w) and v + ticks < lo.get(j, 1 << 60):
                        lo[j] = v + ticks
                        heapq.heappush(heap, (v + ticks, j))
            # Longest: in topological order. Tarjan numbers components from the end.
            hi = {j: r[1] for j, r in starts.items()}
            for i in sorted(done, key=lambda q: -comp[q]):
                v = hi.get(i)
                if cyc[i]:
                    v = None
                    hi[i] = None
                for j, c, ticks, info, w in self.rows[i]:
                    if j is None or blocked(info, w):
                        continue
                    if v is None:
                        hi[j] = None
                    elif j not in hi:
                        hi[j] = v + ticks
                    elif hi[j] is not None:
                        hi[j] = max(hi[j], v + ticks)
            for i in done:
                a, l, h = self.pcs[i], lo[i], hi[i]
                seen_side = False
                wait_here = False
                for j, c, ticks, info, w in self.rows[i]:
                    if info.side:
                        seen_side = True
                        if last:
                            continue
                    if w:
                        wait_here = True
                    elif info.own:
                        note(table, '%do' % a, src, l + c, None if h is None else h + c)
                if seen_side:
                    note(table, '%ds' % a, src, l, h)
                if not last and (wait_here or asks[a]):
                    note(arrive, str(a), src, l, h)
        return table, arrive

    def shortest(self, source, middle, target):
        """{target: {source: [ticks]}}: from a source through `middle` passes of that kind to a target."""
        res = {}
        groups = {}
        for i, row in enumerate(self.rows):
            for j, c, ticks, info, w in row:
                if source(info) and j is not None:
                    g = groups.setdefault(self.pcs[i], {})
                    g[j] = min(g.get(j, 1 << 60), ticks - c if info.wait or w else ticks - c)
        for src, starts in groups.items():
            best = {(j, 0): v for j, v in starts.items()}
            heap = [(v, j, 0) for j, v in starts.items()]
            heapq.heapify(heap)
            done = set()
            while heap:
                v, i, layer = heapq.heappop(heap)
                if (i, layer) in done:
                    continue
                done.add((i, layer))
                a = str(self.pcs[i])
                for j, c, ticks, info, w in self.rows[i]:
                    nl = layer
                    if target(info) and layer == middle:
                        r = res.setdefault(a, {})
                        if str(src) not in r or v < r[str(src)][0]:
                            r[str(src)] = [v]
                        continue
                    if source(info):
                        nl += 1
                    if j is None:
                        continue
                    k = (j, nl)
                    if v + ticks < best.get(k, 1 << 60):
                        best[k] = v + ticks
                        heapq.heappush(heap, (v + ticks, j, nl))
        return res

    def lane(self):
        """Longest way from one append to the next."""
        n = self.n
        follow = [[j for j, c, ticks, info, w in row if j is not None and info.append is None] for row in self.rows]
        comp, count = components(n, follow)
        cyc = cyclic(comp, count, follow)
        groups = {}
        for i, row in enumerate(self.rows):
            for j, c, ticks, info, w in row:
                if info.append is not None and j is not None:
                    g = groups.setdefault((self.pcs[i], info.append), {})
                    g[j] = max(g.get(j, 0), ticks - c)
        res = {}
        for (p, bits), starts in groups.items():
            seen, todo = set(starts), list(starts)
            while todo:
                i = todo.pop()
                for j in follow[i]:
                    if j not in seen:
                        seen.add(j)
                        todo.append(j)
            hi = dict(starts)
            for i in sorted(seen, key=lambda q: -comp[q]):
                v = None if cyc[comp[i]] else hi.get(i)
                for j, c, ticks, info, w in self.rows[i]:
                    if info.append is not None:
                        k = (p, self.pcs[i])
                        if k not in res:
                            res[k] = [bits, v]
                        elif res[k][1] is not None:
                            res[k][1] = None if v is None else max(res[k][1], v)
                        continue
                    if j is None:
                        continue
                    if v is None:
                        hi[j] = None
                    elif j not in hi:
                        hi[j] = v + ticks
                    elif hi[j] is not None:
                        hi[j] = max(hi[j], v + ticks)
        return [[p, l, b, t] for (p, l), (b, t) in sorted(res.items())]

    def clocks(self, table):
        q = self.div
        return {a: {b: [4 * (lo * q // 256), None if hi is None else 4 * -(-hi * q // 256)] for b, (lo, hi) in r.items()}
                for a, r in table.items()}

    def all(self):
        wait, arrive = self.since(False)
        last, _ = self.since(True)
        t = {'since_wait': wait, 'since_last': last, 'arrive': arrive,
             'take1': self.shortest(lambda f: f.take, 0, lambda f: f.ask),
             'take2': self.shortest(lambda f: f.take, 1, lambda f: f.ask),
             'give2': self.shortest(lambda f: f.give, 1, lambda f: f.give or f.check),
             'lane': self.lane()}
        t['clocks'] = {k: self.clocks(t[k]) for k in ('since_wait', 'since_last', 'arrive')}
        return t


def certificate(name, words, base, config, pads, filters=None, **kw):
    """Explore a program. Returns (certificate, explorer, graph). Raises Open."""
    tries, last = [], None
    for cells, live_stores in ((True, True), (True, False), (False, True), (False, False)):
        ex = Explorer(words, base, config, pads, live_stores=live_stores, cells=cells, **kw)
        if not cells and (tries or not any(ex.plain(d, 'st') for d in ex.ins.values())):
            break
        try:
            tries.append(ex.run())
        except Open as e:
            last = last or e
            continue
        if not ex.widened or not ex.stores:
            break
    if not tries:
        raise last
    ex = min(tries, key=lambda e: sum(map(len, e.widened.values())))
    g = Graph(ex.states, ex.outs)
    polls = find_polls(g, ex.ins)
    t = Times(g, ex.ins, polls, config['div']).all()
    cert = {'program': name, 'base': base, 'words': list(words), 'config': dict(config), 'pads': pads,
            'filters': filters or [0] * 8, 'constants': sorted(ex.constants), 'cells': ex.cells,
            'loose_stores': sorted(ex.loose),
            'states': [list(s[:STACK]) + [list(s[STACK])] + list(s[STACK + 1:CELLS]) + [list(s[CELLS])] for s in ex.states],
            'next': g.next, 'polls': polls, 'times': t}
    return cert, ex, g


def save(cert, path):
    data = json.dumps(cert, separators=(',', ':'), sort_keys=True).encode()
    with open(path, 'wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0, filename='') as f:
        f.write(data)
    return len(data), hashlib.sha256(data).hexdigest()
