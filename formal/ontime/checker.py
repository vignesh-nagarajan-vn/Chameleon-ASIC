#!/usr/bin/env python3
"""Checks timing certificates. Written from docs/isa.md, docs/architecture.md and format.md alone.

    python3 formal/ontime/checker.py FILE.json.gz [FILE...]

A certificate lists abstract states of one engine and the times that follow from them (format.md). This file
decodes the program by itself, runs the instruction of every state, checks that the listed next states cover
every outcome, and computes the polls and all time tables again. It has its own reading of the instruction set,
so do not repair it by looking at the explorer, the model or the RTL. Only the standard library is used.
"""
import gc
import gzip
import heapq
import json
import sys

# A state, as in format.md section 2. `..V` is a value, `..K` the mask of its known bits. Inside of this file the
# list of cells is not a list in the state: its numbers follow from place CELLS on.
PC, XV, XK, YV, YK, OV, OK, ON, IV, IK, IN, Z, C, T, STACK, MV, MK, LSEL, PV, PK, EV, EK, CELLS = range(23)
M16, M32 = 0xFFFF, 0xFFFFFFFF

# What can happen while an instruction runs, as bits.
WAIT, LATE, OWN, TAKE, GIVE, SIDE = 1, 2, 4, 8, 16, 32

INF = 1 << 60            # stands for "no longest way"
MAX_SPLITS = 200_000     # for one outcome, so that a strange cover ends in a reject and not in a hang

OPS = ("nop jmp call ret wait set out in mov pull push lane evt ld st - add sub and or xor shl shr cmp "
       "- - - - - - halt -").split()
CONDS = "always !x x-- !y y-- x!=y pin !pin osre !osre z !z c !c t !t flag !flag lane !lane txe rxf".split()
POLLED = {"pin", "flag", "lane", "txe", "rxf"}

KEYS = {"program", "base", "words", "config", "pads", "filters", "cells", "constants", "loose_stores", "states",
        "next", "polls", "times"}
CONFIG = {"entry": range(1024), "wrap_bottom": range(1024), "wrap_top": range(1024), "div": range(1 << 24),
          "out_right": range(2), "in_right": range(2), "pull_bits": (8, 16, 32), "push_bits": (8, 16, 32),
          "autopull": range(2), "autopush": range(2), "side_base": range(8), "side_count": range(4),
          "out_base": range(8), "in_base": range(8)}
TABLES = ("since_wait", "since_last", "arrive", "take1", "take2", "give2")


class Reject(Exception):
    """The certificate is wrong. The text is the first reason."""


def need(ok, why):
    if not ok:
        raise Reject(why)


def whole(v, allowed):
    return type(v) is int and v in allowed


# Arithmetic on partly known 16-bit numbers (format.md section 3, "Sums").

def add(av, ak, bv, bk):
    am, bm, sv = ak ^ M16, bk ^ M16, av + bv
    mu = ((am + bm + sv) ^ sv) | am | bm
    return sv & ~mu & M16, ~mu & M16


def sub(av, ak, bv, bk):
    am, bm, dv = ak ^ M16, bk ^ M16, av - bv
    mu = ((dv + am) ^ (dv - bm)) | am | bm
    return dv & ~mu & M16, ~mu & M16


def submasks(u):
    """Every number whose ones are all in `u`."""
    m = u
    while True:
        yield m
        if not m:
            return
        m = (m - 1) & u


def reverse(v, width):
    return int(format(v, f"0{width}b")[::-1], 2)


class Program:
    """The decoded program. `run[pc](state)` gives the outcomes of a state at `pc` as (next state, kind)."""

    def __init__(self, cert, states):
        self.base, self.words, self.cfg = cert["base"], cert["words"], cert["config"]
        self.pads = [(p["src"], p["oe"], p["od"]) for p in cert["pads"]]
        self.constants, self.code = set(cert["constants"]), {s[PC] for s in states}
        self.cells = {a: CELLS + 2 * i for i, a in enumerate(cert["cells"])}
        self.loose, self.loose_used = set(cert["loose_stores"]), set()
        for a in self.cells:
            need(a not in self.code, f"cells: address {a} is executed, and code has to be constant")
        self.run, self.op, self.cond, self.operands = {}, {}, {}, {}
        self.kinds = {}      # (address, ticks, completion, events) to a number, in order
        for pc in sorted(self.code):
            need(0 <= pc - self.base < len(self.words), f"address {pc}: executed, but outside of words")
            w = self.words[pc - self.base]
            self.op[pc], self.operands[pc] = OPS[w >> 27], w & 0x3FFFF
            self.run[pc] = self.compile(pc, w)

    def compile(self, pc, w):
        """The frame of every instruction: delay, side-set and the next address."""
        op, a, delay, cfg = OPS[w >> 27], w & 0x3FFFF, w >> 22 & 31, self.cfg
        after = cfg["wrap_bottom"] if pc == cfg["wrap_top"] else (pc + 1) % 1024
        mask = value = 0
        if w >> 21 & 1:
            for i in range(cfg["side_count"]):
                bit = 1 << (cfg["side_base"] + i) % 8
                mask |= bit
                value |= bit if w >> 18 + i & 1 else 0
        act = getattr(self, "op_" + op)(pc, a, mask, after) if op != "-" else None
        if act is None:              # a reserved word halts and does nothing, not even its side-set (R4)
            return lambda s: []
        pads, changed, kinds = self.touched(PV, mask), self.changed, self.kinds

        def run(s):
            n, side = s[:], 0
            n[PC] = after
            if mask:
                n[PV], n[PK] = s[PV] & ~mask | value, s[PK] | mask
                if pads and changed(s, n, pads):
                    side = SIDE
            return [(o, kinds.setdefault((pc, c + 1 + delay, c, what | side), len(kinds))) for o, c, what in act(n)]
        return run

    # Pins and pads.

    def touched(self, which, mask):
        """The pads whose value (`PV`) or enable (`EV`) is among the engine pins of `mask`."""
        return [p for p in self.pads if (k := p[0] if which == PV else p[1]) is not None and mask >> k & 1]

    @staticmethod
    def level(s, pad):
        """0, 1, "z", "fixed", or None for unknown."""
        src, oe, od = pad
        on = 1 if oe is None else s[EV] >> oe & 1 if s[EK] >> oe & 1 else None
        if on == 0:
            return "z"
        v = "fixed" if src is None else s[PV] >> src & 1 if s[PK] >> src & 1 else None
        if od and v == 1:
            return "z"
        return None if on is None else v

    def changed(self, before, after, pads):
        for p in pads:
            was = self.level(before, p)
            if was is None or was != self.level(after, p):
                return True
        return False

    def writer(self, which, mask, side):
        """A function that writes engine pins and says if that is an edge. Side-set wins on the values."""
        if which == PV:
            mask &= ~side
        pads = self.touched(which, mask)

        def write(s, v, k):
            old = s[:] if pads else None
            s[which] = s[which] & ~mask | v & k & mask
            s[which + 1] = s[which + 1] & ~mask | k & mask
            return OWN if pads and self.changed(old, s, pads) else 0
        return write

    # Instructions. Each returns a function from a state to [(next state or None, completion, events)], or None for
    # a reserved word. The function gets its own copy of the state, with the side-set done and PC one further.

    def op_nop(self, pc, a, side, after):
        return lambda s: [(s, 0, 0)]

    def op_halt(self, pc, a, side, after):
        return lambda s: [(None, 0, 0)]

    def condition(self, name):
        """A function from a state to (state if the condition holds, state if not), with None for never."""
        bare = name.lstrip("!")
        if name == "always":
            return lambda s: (s, None)
        if name in ("!x", "x--", "!y", "y--"):
            r, count = (XV if "x" in name else YV), name.endswith("--")

            def f(s):
                v, u = s[r], s[r + 1] ^ M16
                zero = some = None
                if v == 0:
                    zero = s[:]
                    zero[r], zero[r + 1] = (M16 if count else 0), M16
                if v or u:
                    some = s[:]
                    if v == 0 and u & (u - 1) == 0:
                        v, u = u, 0
                    some[r], some[r + 1] = sub(v, u ^ M16, 1, M16) if count else (v, u ^ M16)
                return (some, zero) if count else (zero, some)
        elif name == "x!=y":
            def f(s):
                same = differ = None
                if not (s[XV] ^ s[YV]) & s[XK] & s[YK]:
                    same = s[:]
                    same[XV] = same[YV] = s[XV] | s[YV]
                    same[XK] = same[YK] = s[XK] | s[YK]
                if same is None or s[XK] & s[YK] != M16:
                    differ = s[:]
                return differ, same
        elif bare in POLLED:
            return lambda s: (s, s[:])
        elif bare == "osre":
            def f(s):
                empty, rest = (s[:] if s[ON] <= 0 else None), (s[:] if s[ON] else None)
                if empty:
                    empty[ON] = 0
                return (empty, rest) if name == "osre" else (rest, empty)
        else:
            flag = {"z": Z, "c": C, "t": T}[bare]

            def f(s):
                one, zero = (s[:] if s[flag] else None), (s[:] if s[flag] != 1 else None)
                if one:
                    one[flag] = 1
                if zero:
                    zero[flag] = 0
                return (one, zero) if name == bare else (zero, one)
        return f

    def op_jmp(self, pc, a, side, after):
        if a >> 13 >= len(CONDS):
            return None
        name, goal = CONDS[a >> 13], a & 1023
        self.cond[pc], test = name, self.condition(name)
        loop = (XV if name == "x--" else YV) if name in ("x--", "y--") and goal == pc else None
        turn = (self.words[pc - self.base] >> 22 & 31) + 1

        def f(s):
            if loop is not None and s[loop + 1] == M16:      # a counted loop is one outcome
                v, s[loop] = s[loop], M16
                return [(s, v * turn, 0)]
            yes, no = test(s)
            res = [(no, 0, 0)] if no else []
            if yes:
                yes[PC] = goal
                res.append((yes, 0, 0))
            return res
        return f

    def subroutine(self, pc, a, go):
        """CALL and RET. `go` gives the new address and stack, or None to halt without any effect (R4)."""
        if a >> 13 >= len(CONDS):
            return None
        self.cond[pc] = CONDS[a >> 13]
        test = self.condition(self.cond[pc])

        def f(s):
            yes, no = test(s)
            res = [(no, 0, 0)] if no else []
            if yes and (to := go(yes[STACK])):
                yes[PC], yes[STACK] = to
                res.append((yes, 0, 0))
            return res
        return f

    def op_call(self, pc, a, side, after):
        return self.subroutine(pc, a, lambda stack: (a & 1023, stack + (after,)) if len(stack) < 2 else None)

    def op_ret(self, pc, a, side, after):
        return self.subroutine(pc, a, lambda stack: (stack[-1], stack[:-1]) if stack else None)

    def op_wait(self, pc, a, side, after):
        limit, src = a >> 17 & 1, a >> 12 & 15
        if src > 5:
            return None

        def f(s):
            if src == 5 and s[XK] == M16 and (not limit or s[MK] == M16):
                if not limit:
                    return [(s, s[XV], 0)]
                s[T] = int(s[XV] > s[MV])
                return [(s, min(s[XV], s[MV]), LATE if s[T] else 0)]
            if not limit:
                return [(s, 0, WAIT)]
            late = s[:]
            s[T], late[T] = 0, 1
            return [(s, 0, WAIT), (late, s[MV] if s[MK] == M16 else 0, WAIT | LATE)]
        return f

    def op_set(self, pc, a, side, after):
        what = a >> 16
        if what < 2:
            write = self.writer((PV, EV)[what], a >> 8 & 255, side)
            return lambda s: [(s, 0, write(s, a & 255, 255))]
        r = (XV, YV)[what - 2]

        def f(s):
            s[r], s[r + 1] = a & M16, M16
            return [(s, 0, 0)]
        return f

    def pulled(self, s):
        """The state after a word came from the FIFO into `OSR`."""
        bits = self.cfg["pull_bits"]
        s[OV], s[OK], s[ON] = 0, 0 if self.cfg["out_right"] else (1 << 32 - bits) - 1, bits
        return s

    def jumps(self, s, v, k, what):
        """One outcome for each address that the low 10 bits can be."""
        u = ~k & 1023
        need(u.bit_count() <= 8, "the next address has more than 8 unknown bits")
        res = []
        for m in submasks(u):
            n = s[:]
            n[PC] = v & 1023 | m
            res.append((n, 0, what))
        return res

    def op_out(self, pc, a, side, after):
        dst, n = a >> 15, a & 31 or 32
        low, right, auto = (1 << n) - 1, self.cfg["out_right"], self.cfg["autopull"]
        turn = self.cfg["out_base"]
        rot = [(b << turn | b >> 8 - turn) & 255 for b in range(256)]
        write = self.writer((PV, EV)[dst], rot[low & 255], side) if dst < 2 else None

        def shift(s, what):
            v, k = s[OV], s[OK]
            if right:
                bv, bk = v & low, k & low
                s[OV], s[OK] = v >> n, k >> n | M32 ^ M32 >> n
            else:
                bv, bk = v >> 32 - n, k >> 32 - n
                s[OV], s[OK] = v << n & M32, (k << n | low) & M32
            bk |= M32 ^ low
            if s[ON] > 0:
                s[ON] = max(0, s[ON] - n)
            if dst < 2:
                what |= write(s, rot[bv & 255], rot[bk & 255])
            elif dst < 4:
                r = (XV, YV)[dst - 2]
                s[r], s[r + 1] = bv & M16, bk & M16
            elif dst == 5:
                what |= WAIT
            elif dst == 6:
                return self.jumps(s, bv, bk, what)
            elif dst == 7:
                s[IV], s[IK], s[IN] = bv, bk, n
            return [(s, 0, what)]

        def f(s):
            if not auto or s[ON] > 0:
                return shift(s, 0)
            if s[ON] == 0:
                return shift(self.pulled(s), WAIT | TAKE)
            return shift(self.pulled(s[:]), WAIT | TAKE) + shift(s, 0)
        return f

    def op_in(self, pc, a, side, after):
        src, n = a >> 15, a & 31 or 32
        low, right = (1 << n) - 1, self.cfg["in_right"]
        auto, full = self.cfg["autopush"], self.cfg["push_bits"]
        fixed = {0: (0, M32 ^ 255), 3: (0, M32), 4: (0, 0), 5: (0, 0), 7: (0, 0)}.get(src)
        pair, high = {1: (XV, M32 ^ M16), 2: (YV, M32 ^ M16), 6: (OV, 0)}.get(src, (None, 0))
        first = WAIT if src == 4 else 0

        def f(s):
            v, k = fixed or (s[pair], s[pair + 1] | high)
            if right:
                s[IV] = s[IV] >> n | (v & low) << 32 - n
                s[IK] = s[IK] >> n | (k & low) << 32 - n
            else:
                s[IV], s[IK] = (s[IV] << n | v & low) & M32, (s[IK] << n | k & low) & M32
            if s[IN] >= 0:
                s[IN] = min(32, s[IN] + n)
            res = [] if auto and s[IN] >= full else [(s, 0, first)]
            if auto and (s[IN] < 0 or s[IN] >= full):
                p = s[:]
                p[IV], p[IK], p[IN] = 0, M32, 0
                res.append((p, 0, WAIT | GIVE))
            return res
        return f

    def op_mov(self, pc, a, side, after):
        dst, src, how = a >> 14, a >> 10 & 15, a >> 8 & 3
        if dst > 8 or src > 8 or how == 3:
            return None
        width = (8, 8, 16, 16, 32, 32, 10, 16, 1)[dst]
        full = (1 << width) - 1
        write = self.writer((PV, EV)[dst], 255, side) if dst < 2 else None
        fixed = {0: (0, M32 ^ 255), 3: (0, M32), 7: (0, 0), 8: (0, M32 ^ 255)}.get(src)
        pair, high = {1: (XV, M32 ^ M16), 2: (YV, M32 ^ M16), 4: (IV, 0), 5: (OV, 0)}.get(src, (None, 0))

        def f(s):
            if fixed:
                v, k = fixed
            elif pair:
                v, k = s[pair], s[pair + 1] | high
            else:                                            # status
                v = k = 0
                for i, b in enumerate((s[Z], s[C], s[T], 2 if s[ON] < 0 else int(s[ON] == 0))):
                    if b < 2:
                        v, k = v | b << i, k | 1 << i
            v, k = v & full, k & full
            if how == 1:
                v = ~v & k
            elif how == 2:
                v, k = reverse(v, width), reverse(k, width)
            what = 0
            if dst < 2:
                what = write(s, v, k)
            elif dst == 2:
                s[XV], s[XK] = v, k
            elif dst == 3:
                s[YV], s[YK] = v, k
            elif dst == 4:
                s[IV], s[IK], s[IN] = v, k, 0
            elif dst == 5:
                s[OV], s[OK], s[ON] = v, k, 32
            elif dst == 6:
                return self.jumps(s, v, k, 0)
            elif dst == 7:
                s[MV], s[MK] = v, k
            else:
                s[LSEL] = v if k else 2
            return [(s, 0, what)]
        return f

    def op_pull(self, pc, a, side, after):
        if a >> 17:
            return lambda s: [(self.pulled(s), 0, WAIT | TAKE)]

        def f(s):
            empty = s[:]
            empty[ON] = 0
            return [(self.pulled(s), 0, TAKE), (empty, 0, TAKE)]
        return f

    def op_push(self, pc, a, side, after):
        what = GIVE | (WAIT if a >> 17 else 0)

        def f(s):
            s[IV], s[IK], s[IN] = 0, M32, 0
            return [(s, 0, what)]
        return f

    def op_lane(self, pc, a, side, after):
        which = a >> 15
        if which > 5:
            return None
        if which:
            return lambda s: [(s, 0, WAIT if which == 3 else 0)]

        def f(s):
            s[LSEL] = a & 1
            return [(s, 0, 0)]
        return f

    def op_evt(self, pc, a, side, after):
        return None if a >> 16 == 3 else lambda s: [(s, 0, 0)]

    def op_ld(self, pc, a, side, after):
        reg, base, inc, off = a >> 15, a >> 13 & 3, a >> 12 & 1, a & 1023
        if reg > 5 or base == 3:
            return None
        r, cells = (None, XV, YV)[base], self.cells
        followed = self.constants | cells.keys()

        def load(s, at):
            """One outcome, with the word at the address `at`, or with an unknown word for None."""
            if at is None:
                word, k = 0, 0
            elif at in cells:
                word, k = s[cells[at]], s[cells[at] + 1]
            else:
                word, k = self.words[at - self.base], M32
            if reg < 3:
                if reg != 1:
                    s[XV], s[XK] = word & M16, k & M16
                if reg:
                    half = 0 if reg == 1 else 16
                    s[YV], s[YK] = word >> half & M16, k >> half & M16
            elif reg == 3:
                s[OV], s[OK], s[ON] = word, k, 32
            elif reg == 4:
                s[IV], s[IK], s[IN] = word, k, 32
            else:
                need(k & 1023 == 1023, "LD pc with unknown bits")
                s[PC] = word & 1023
            return s, 1, 0

        def f(s):
            if r is None:
                return [load(s, off if off in followed else None)]
            v, u = s[r], s[r + 1] ^ M16
            if u.bit_count() <= 8:
                values = [v | m for m in submasks(u)]
                if all((x + off) % 1024 in followed for x in values):
                    res = []
                    for x in values:
                        n = s[:]
                        n[r], n[r + 1] = (x + inc) & M16, M16
                        res.append(load(n, (x + off) % 1024))
                    return res
            if inc:
                s[r], s[r + 1] = add(s[r], s[r + 1], 1, M16)
            return [load(s, None)]
        return f

    def op_st(self, pc, a, side, after):
        reg, base, inc, off = a >> 15, a >> 13 & 3, a >> 12 & 1, a & 1023
        if reg == 7 or base == 3:
            return None
        r, cells, seen, loose = (None, XV, YV)[base], self.cells, {}, pc in self.loose
        high = M32 ^ M16

        def targets(v, u):
            """The places of the cells that the store can hit, and if it hits exactly one address."""
            if u.bit_count() > 8:
                need(loose, "a store without a bound on its address is not in loose_stores")
                self.loose_used.add(pc)
                return (), False
            at = {(v + m + off) % 1024 for m in submasks(u)}
            if at & self.code or at & self.constants:
                need(loose, "a store that can hit code or constants is not in loose_stores")
                self.loose_used.add(pc)
            return ([cells[x] for x in at if x in cells] if len(at) == 1 or not loose else ()), len(at) == 1

        def f(s):
            where = (0, 0) if r is None else (s[r], s[r + 1] ^ M16)
            hit = seen.get(where)
            if hit is None:
                hit = seen[where] = targets(*where)
            for q in hit[0]:
                if not hit[1] or reg == 6:
                    s[q:q + 2] = 0, 0
                elif reg == 2:
                    s[q:q + 2] = s[YV] << 16 | s[XV], s[YK] << 16 | s[XK]
                elif reg == 5:
                    s[q:q + 2] = 0, M32 ^ 255
                else:
                    p = (XV, YV, None, OV, IV)[reg]
                    s[q:q + 2] = s[p], s[p + 1] | (high if reg < 2 else 0)
            if r is not None and inc:
                s[r], s[r + 1] = add(s[r], s[r + 1], 1, M16)
            return [(s, 1, 0)]
        return f

    def op_add(self, pc, a, side, after):
        """All of the ALU."""
        op, d = self.op[pc], YV if a >> 17 else XV
        r = (YV if a & 1 else XV) if a >> 16 & 1 else None
        imm, shifts, minus = a & M16, op in ("shl", "shr"), op in ("sub", "cmp")

        def f(s):
            av, ak = s[d], s[d + 1]
            bv, bk = (imm, M16) if r is None else (s[r], s[r + 1])
            if shifts:
                n = bv & 31
                if bk & 31 != 31:
                    s[d], s[d + 1], s[Z], s[C] = 0, 0, 2, 2
                    return [(s, 0, 0)]
                if op == "shl":
                    v, k, bit = av << n & M16, (ak << n | (1 << n) - 1) & M16, 16 - n
                else:
                    v, k, bit = av >> n, (ak >> n | M16 ^ M16 >> n) & M16, n - 1
                if n > 16:
                    s[C] = 0
                elif n:
                    s[C] = av >> bit & 1 if ak >> bit & 1 else 2
            elif op == "add":
                v, k = add(av, ak, bv, bk)
                s[C] = 1 if av + bv > M16 else 0 if (av | ak ^ M16) + (bv | bk ^ M16) <= M16 else 2
            elif minus:
                v, k = sub(av, ak, bv, bk)
                s[C] = 1 if av >= (bv | bk ^ M16) else 0 if (av | ak ^ M16) < bv else 2
            elif op == "and":
                v, k = av & bv, ak & bk | ak & ~av | bk & ~bv
            elif op == "or":
                v, k = av | bv, ak & bk | av | bv
            else:
                v, k = (av ^ bv) & ak & bk, ak & bk
            res = []
            if v == 0 and not (minus and (av ^ bv) & ak & bk):
                n = s[:]
                n[Z] = 1
                if minus:                    # both sides were equal: they share what is known, and nothing is borrowed
                    n[C] = 1
                    for q in (d, r):
                        if q is not None:
                            n[q], n[q + 1] = av | bv, ak | bk
                if op != "cmp":
                    n[d], n[d + 1] = 0, M16
                res.append((n, 0, 0))
            if v or k != M16:
                s[Z] = 0
                if op != "cmp":
                    s[d], s[d + 1] = v, k
                res.append((s, 0, 0))
            return res
        return f

    op_sub = op_and = op_or = op_xor = op_shl = op_shr = op_cmp = op_add


# The cover (format.md section 3).

def meet(a, b):
    """True if some engine state fits both."""
    if (a[PC] != b[PC] or a[STACK] != b[STACK]
            or (a[XV] ^ b[XV]) & a[XK] & b[XK] or (a[YV] ^ b[YV]) & a[YK] & b[YK]
            or (a[OV] ^ b[OV]) & a[OK] & b[OK] or (a[IV] ^ b[IV]) & a[IK] & b[IK]
            or (a[MV] ^ b[MV]) & a[MK] & b[MK] or (a[PV] ^ b[PV]) & a[PK] & b[PK]
            or (a[EV] ^ b[EV]) & a[EK] & b[EK]
            or a[ON] != b[ON] and a[ON] >= 0 and b[ON] >= 0 or a[IN] != b[IN] and a[IN] >= 0 and b[IN] >= 0
            or a[Z] + b[Z] == 1 or a[C] + b[C] == 1 or a[T] + b[T] == 1 or a[LSEL] + b[LSEL] == 1):
        return False
    return not any((a[r] ^ b[r]) & a[r + 1] & b[r + 1] for r in range(CELLS, len(a), 2))


def extra(o, c):
    """What `c` knows and `o` does not: [(place, bits)], and the places of flags and counts."""
    bits = [(r, m) for r in (XV, YV, OV, IV, MV, PV, EV, *range(CELLS, len(o), 2)) if (m := c[r + 1] & ~o[r + 1])]
    return bits, [q for q in (Z, C, T, LSEL) if o[q] == 2 != c[q]] + [q for q in (ON, IN) if o[q] < 0 <= c[q]]


def covered(o, states, budget):
    """True if every engine state of `o` fits one of `states`. Cuts away what the nearest one holds."""
    states = [c for c in states if meet(o, c)]
    if not states:
        return False
    plans = [extra(o, c) for c in states]
    cost = [sum(m.bit_count() for _, m in bits) + 32 * len(small) for bits, small in plans]
    best = cost.index(min(cost))
    if cost[best] == 0:
        return True
    c, (bits, small) = states.pop(best), plans[best]
    o = o[:]

    def rest(change):
        """`o` with one bit, flag or count that `c` does not have."""
        budget[0] -= 1
        need(budget[0] > 0, "the cover needs too many splits")
        part = o[:]
        for q, v in change:
            part[q] = v
        return covered(part, states, budget)

    for r, m in bits:
        while m:
            bit = m & -m
            m ^= bit
            if not rest(((r, o[r] | ~c[r] & bit), (r + 1, o[r + 1] | bit))):
                return False
            o[r], o[r + 1] = o[r] | c[r] & bit, o[r + 1] | bit
    for q in small:
        for v in range(33) if q in (ON, IN) else (0, 1):
            if v != c[q] and not rest(((q, v),)):
                return False
        o[q] = c[q]
    return True


def check_step(outs, nexts, states):
    """Both rules for one state. Returns the edges of the graph, as (next state, kind)."""
    edges, left, odd = set(), outs, nexts
    if len(outs) * len(nexts) > 64 and len({k for _, k in outs}) == 1:
        # A table. All outcomes are of one kind, so one meeting is enough for each next state. Equal ones go first.
        kind, have, want = outs[0][1], {tuple(states[j]) for j in nexts}, {tuple(o) for o, _ in outs}
        edges = {(j, kind) for j in nexts if tuple(states[j]) in want}
        odd = [j for j in nexts if (j, kind) not in edges]
        left = [(o, k) for o, k in outs if tuple(o) not in have]
    for o, kind in outs if odd else ():
        for j in odd:
            if meet(o, states[j]):
                edges.add((j, kind))
    group = [states[j] for j in nexts]
    for o, _ in left:
        need(o in group or covered(o, group, [MAX_SPLITS]), f"no next states cover the outcome {o}")
    met = {j for j, _ in edges}
    for j in nexts:
        need(j in met, f"next state {j} at address {states[j][PC]} meets no outcome")
    return sorted(edges)


# Graph work. `out[i]` lists (next state, kind), and `cut[kind]` takes transitions out.

def components(out, cut):
    """The strongly connected parts in the order of the ways: a number for a state alone, a list for a cycle."""
    count = [0] * len(out)
    for ways in out:
        for j, k in ways:
            if not cut[k]:
                count[j] += 1
    order = [i for i, c in enumerate(count) if not c]
    for i in order:                          # grows while it runs
        for j, k in out[i]:
            if not cut[k]:
                count[j] -= 1
                if not count[j]:
                    order.append(j)
    if len(order) == len(out):
        return order
    # What is left has a cycle in it or before it. Tarjan's algorithm, without recursion.
    index, low, stack, found = {}, {}, [], []
    for root, c in enumerate(count):
        if not c or root in index:
            continue
        index[root] = low[root] = len(index)
        stack.append(root)
        work = [(root, iter(out[root]))]
        while work:
            i, ways = work[-1]
            for j, k in ways:
                if cut[k]:
                    continue
                if j not in index:
                    index[j] = low[j] = len(index)
                    stack.append(j)
                    work.append((j, iter(out[j])))
                    break
                if low[j] < low[i]:          # a finished part has `low` INF
                    low[i] = low[j]
            else:
                work.pop()
                if low[i] < index[i]:
                    up = work[-1][0]
                    low[up] = min(low[up], low[i])
                    continue
                part = []
                while not part or part[-1] != i:
                    part.append(stack.pop())
                    low[part[-1]] = INF
                alone = len(part) == 1 and not any(j == i and not cut[k] for j, k in out[i])
                found.append(i if alone else part)
    return order + found[::-1]


def put(table, key, a, b):
    """Widens the entry of `key` to hold `a` and `b`."""
    old = table.get(key)
    if old is None:
        table[key] = a, b
    elif a < old[0] or b > old[1]:
        table[key] = min(a, old[0]), max(b, old[1])


def spread(out, ticks, cut, got, order):
    """Carries times along the ways. `got[i]` maps a source to its (shortest, longest) time at the issue of state
    `i`, or is None. At first it holds what enters at `i`. There is no longest way through a cycle."""
    for part in order:
        if type(part) is int:
            here = got[part]
            if here:
                for j, k in out[part]:
                    if not cut[k]:
                        t, there = ticks[k], got[j]
                        if there:
                            for key, (a, b) in here.items():
                                put(there, key, a + t, b + t)
                        else:
                            got[j] = {key: (a + t, b + t) for key, (a, b) in here.items()}
            continue
        inside, starts = set(part), {}
        for i in part:
            for key, (a, _) in (got[i] or {}).items():
                starts.setdefault(key, []).append((a, i))
            got[i] = {}
        for key, heap in starts.items():
            heapq.heapify(heap)
            while heap:
                a, i = heapq.heappop(heap)
                if key not in got[i]:
                    got[i][key] = a, INF
                    for j, k in out[i]:
                        if not cut[k] and j in inside and key not in got[j]:
                            heapq.heappush(heap, (a + ticks[k], j))
        for i in part:
            for j, k in out[i]:
                if not cut[k] and j not in inside:
                    got[j] = got[j] or {}
                    for key, (a, _) in got[i].items():
                        put(got[j], key, a + ticks[k], INF)
    return got


class Times:
    """Polls and time tables (format.md sections 5 and 6)."""

    def __init__(self, prog, states, out, ends):
        self.prog, self.out, self.ends = prog, out, ends
        self.pc, self.kinds = [s[PC] for s in states], list(prog.kinds)
        self.ticks = [k[1] for k in self.kinds]
        self.polls = self.find_polls()
        self.tables = self.find_times(max(prog.cfg["div"], 256))

    def find_polls(self):
        out, pc, kinds, cond = self.out, self.pc, self.kinds, self.prog.cond
        polls, found = {}, []
        cut = [bool(what & (WAIT | SIDE | OWN)) for _, _, _, what in kinds]
        for part in components(out, cut):
            if type(part) is list:
                here = {pc[i] for i in part if cond.get(pc[i], "").lstrip("!") in POLLED}
                polls.update((a, cond[a].lstrip("!")) for a in here)
                found.append((here, part, cut))
        cut2 = [c or k[0] in polls for c, k in zip(cut, kinds)]
        for part in components(out, cut2):
            if type(part) is list:
                here = {pc[i] for i in part if len({j for j, _ in out[i]}) > 1}
                kind = "memory" if any(self.prog.op[pc[i]] == "ld" for i in part) else "data"
                for a in here:
                    polls[a] = "memory" if polls.get(a) == "memory" else kind
                found.append((here, part, cut2))
        period = {}
        for here, part, cut in found:
            for a, t in self.periods(here, part, cut, polls) if here else ():
                period[a] = max(t, period.get(a, 0))
        return {str(a): [kind, period[a] if period.get(a, INF) < INF else None] for a, kind in polls.items()}

    def periods(self, here, part, cut, polls):
        """(address, ticks) of the longest way from each poll of `here` to the next poll, inside of the part."""
        out, pc, ticks, inside = self.out, self.pc, self.ticks, set(part)
        far = {}                             # the longest way from a state to a poll, or -1 if there is none
        endless = False
        for root in part:
            work, above = [] if root in far else [root], set()
            while work:
                i = work[-1]
                above.add(i)
                best, later = -1, None
                for j, k in out[i]:
                    if cut[k] or j not in inside:
                        continue
                    if pc[j] in polls:
                        best = max(best, ticks[k])
                    elif j in above:
                        endless = True       # a cycle without a poll
                    elif j not in far:
                        later = j
                        break
                    elif far[j] >= 0:
                        best = max(best, ticks[k] + far[j])
                if later is None:
                    far[i] = best
                    above.discard(i)
                    work.pop()
                else:
                    work.append(later)
        return [(pc[i], INF if endless else far[i]) for i in part if pc[i] in here and far[i] >= 0]

    def find_times(self, div):
        out, pc, kinds, ticks, op, cond = self.out, self.pc, self.kinds, self.ticks, self.prog.op, self.prog.cond
        polls = {int(a) for a in self.polls}
        addr, done = [str(k[0]) for k in kinds], [k[2] for k in kinds]
        behind = [t - c for t, c in zip(ticks, done)]        # from the completion to the next issue
        waits = [bool(what & WAIT) or a in polls for a, _, _, what in kinds]
        names = [f"{a}!" if what & LATE else str(a) for a, _, _, what in kinds]
        sides = [f"{a}s" if what & SIDE else None for a, _, _, what in kinds]
        owns = [f"{a}o" if what & OWN else None for a, _, _, what in kinds]
        takes, gives = ([bool(k[3] & what) for k in kinds] for what in (TAKE, GIVE))
        asks = [t or cond.get(k[0]) == "txe" for t, k in zip(takes, kinds)]
        fulls = [g or cond.get(k[0]) == "rxf" for g, k in zip(gives, kinds)]
        here = [{k for _, k in ways} | set(self.ends.get(i, ())) for i, ways in enumerate(out)]
        tables = {name: {} for name in TABLES}

        def note(table, to, sources, more=0):
            row = tables[table].setdefault(to, {})
            for key, (a, b) in sources.items():
                put(row, key, a + more, b + more)

        def sweep(seeds, cut, start=False, order=None):
            """`seeds[kind]` is the (source, time) that a transition of this kind gives to its next state."""
            got = [None] * len(out)
            for ways in out:
                for j, k in ways:
                    if seeds[k]:
                        if got[j] is None:
                            got[j] = {}
                        put(got[j], seeds[k][0], seeds[k][1], seeds[k][1])
            if start:
                got[0] = got[0] or {}
                put(got[0], "start", 0, 0)
            return spread(out, ticks, cut, got, order or components(out, cut))

        # Since the wait before.
        got = sweep([(n, b) if w else None for n, b, w in zip(names, behind, waits)], waits, True)
        issue = [w or a or f for w, a, f in zip(waits, asks, fulls)]
        for i, kinds_here in enumerate(here):
            for k in kinds_here if got[i] else ():
                if sides[k]:
                    note("since_wait", sides[k], got[i])
                if issue[k]:
                    note("arrive", addr[k], got[i])
                if owns[k] and not waits[k]:
                    note("since_wait", owns[k], got[i], done[k])
        # Since the wait or edge before.
        last = [(o, b) if o else (n, b) if w else (s, t) if s else None
                for o, n, w, s, b, t in zip(owns, names, waits, sides, behind, ticks)]
        got = sweep(last, [x is not None for x in last], True)
        for i, kinds_here in enumerate(here):
            for k in kinds_here if got[i] else ():
                if sides[k]:
                    note("since_last", sides[k], got[i])
                if owns[k] and not waits[k] and not sides[k]:
                    note("since_last", owns[k], got[i], done[k])
        for k in {k for ways in out for _, k in ways}:       # an own edge behind its own wait or side-set
            if owns[k] and waits[k]:
                note("since_wait", owns[k], {names[k]: (0, 0)})
                note("since_last", owns[k], {names[k]: (0, 0)})
            elif owns[k] and sides[k]:
                note("since_last", owns[k], {sides[k]: (done[k], done[k])})

        # The FIFOs. Way one goes from an event to the next end, way two from an event over an event to an end.
        for one, two, events, stops in (("take1", "take2", takes, asks), (None, "give2", gives, fulls)):
            if not any(events):
                continue
            seeds, order = [(a, b) if e else None for a, b, e in zip(addr, behind, events)], components(out, stops)
            got = sweep(seeds, stops, order=order)
            for i, kinds_here in enumerate(here) if one else ():
                for k in kinds_here:
                    if stops[k] and got[i]:
                        note(one, addr[k], got[i])
            if events != stops:
                got = sweep(seeds, events)
            again = [None] * len(out)
            for i, ways in enumerate(out):
                for j, k in ways if got[i] else ():
                    if events[k]:
                        again[j] = again[j] or {}
                        for key, (a, b) in got[i].items():
                            put(again[j], key, a + ticks[k], b + ticks[k])
            spread(out, ticks, stops, again, order)
            for i, kinds_here in enumerate(here):
                for k in kinds_here:
                    if stops[k] and again[i]:
                        note(two, addr[k], again[i])

        # The lanes.
        longest, bits = {}, {}
        for a, operands in self.prog.operands.items():
            if op[a] == "out" and operands >> 15 == 5:
                bits[a] = operands & 31 or 32
            elif op[a] == "lane" and operands >> 15 == 3:
                bits[a] = 0
        if bits:
            cut = [k[0] in bits for k in kinds]
            got = sweep([(k[0], b) if c else None for k, b, c in zip(kinds, behind, cut)], cut)
            for i, sources in enumerate(got):
                if pc[i] in bits:
                    for p, (_, b) in (sources or {}).items():
                        longest[p, pc[i]] = max(b, longest.get((p, pc[i]), 0))
        lanes = [[p, q, bits[p], None if b >= INF else b] for (p, q), b in sorted(longest.items())]

        res = {"clocks": {}, "lane": lanes}
        for name in TABLES:
            flat = {(to, key): ab for to, row in tables[name].items() for key, ab in row.items()}
            if name in TABLES[3:]:
                res[name] = {key: [a] for key, (a, _) in flat.items()}
            else:
                res[name] = {key: [a, None if b >= INF else b] for key, (a, b) in flat.items()}
                res["clocks"][name] = {key: [4 * (a * div // 256), None if b >= INF else 4 * -(-b * div // 256)]
                                       for key, (a, b) in flat.items()}
        return res


# The file.

def check_shape(cert):
    need(type(cert) is dict, "not an object")
    for key in KEYS ^ cert.keys():
        raise Reject(f"{'missing' if key in KEYS else 'unknown'} key {key!r}")
    need(type(cert["program"]) is str, "program is not a name")
    base, words, cfg = cert["base"], cert["words"], cert["config"]
    need(whole(base, range(1024)) and type(words) is list and 0 < len(words) <= 1024 - base, "base or words")
    need(all(type(w) is int and 0 <= w <= M32 for w in words), "a word is not a 32-bit number")
    need(type(cfg) is dict, "config is not an object")
    for key in CONFIG.keys() ^ cfg.keys():
        raise Reject(f"config: {'missing' if key in CONFIG else 'unknown'} key {key!r}")
    for key, allowed in CONFIG.items():
        need(type(cfg[key]) in (int, bool) and cfg[key] in allowed, f"config: {key} is {cfg[key]!r}")
    need(type(cert["pads"]) is list, "pads is not a list")
    for p in cert["pads"]:
        need(type(p) is dict and p.keys() == {"pad", "src", "oe", "od"} and type(p["pad"]) is str
             and type(p["od"]) is bool and all(p[q] is None or whole(p[q], range(8)) for q in ("src", "oe")),
             f"pad {p!r}")
    filters = cert["filters"]
    need(type(filters) is list and len(filters) == 8 and all(whole(f, (0, 1, 2, 4, 8)) for f in filters), "filters")
    for key in ("constants", "cells", "loose_stores"):
        need(type(cert[key]) is list, f"{key} is not a list")
        for a in cert[key]:
            need(whole(a, range(base, base + len(words))), f"{key}: address {a!r} is outside of words")
    for a in cert["loose_stores"]:
        need(OPS[words[a - base] >> 27] == "st", f"loose_stores: address {a} is no ST")
    cells = cert["cells"]
    need(cells == sorted(set(cells)), "cells: not in increasing order")
    need(not set(cells) & set(cert["constants"]), "cells: an address is also in constants")


def check_states(cert):
    """Checks the form of every state and of every list in `next`. Returns the states in the inner form."""
    states, nexts, width = cert["states"], cert["next"], 2 * len(cert["cells"])
    need(type(states) is list and type(nexts) is list and states, "states or next is no list, or is empty")
    need(len(states) == len(nexts), f"{len(states)} states, but {len(nexts)} lists in next")
    res, number, n8, n16, n32 = [], {int}, ~255, ~M16, ~M32
    for i, s in enumerate(states):
        need(type(s) is list and len(s) == 23 and type(s[STACK]) is list and type(s[CELLS]) is list
             and len(s[CELLS]) == width, f"state {i}: wrong form")
        stack, s = s[STACK], s[:CELLS] + s[CELLS]
        s[STACK] = 0
        need(set(map(type, s)) == number, f"state {i}: an entry is no whole number")
        pc, xv, xk, yv, yk, ov, ok, on, iv, ik, n, z, c, t, _, mv, mk, lsel, pv, pk, ev, ek = s[:CELLS]
        need(not (xk & n16 or yk & n16 or ok & n32 or ik & n32 or mk & n16 or pk & n8 or ek & n8),
             f"state {i}: a mask is out of range")
        need(not (xv & ~xk or yv & ~yk or ov & ~ok or iv & ~ik or mv & ~mk or pv & ~pk or ev & ~ek),
             f"state {i}: a value has a bit that is not known")
        need(not width or not any(s[q + 1] & n32 or s[q] & ~s[q + 1] for q in range(CELLS, CELLS + width, 2)),
             f"state {i}: a cell is out of range or has a bit that is not known")
        need(0 <= pc < 1024 and -1 <= on <= 32 and -1 <= n <= 32 and 0 <= z <= 2 and 0 <= c <= 2 and 0 <= t <= 2
             and 0 <= lsel <= 2, f"state {i}: an address, count or flag is out of range")
        need(len(stack) <= 2 and all(whole(a, range(1024)) for a in stack), f"state {i}: stack {stack!r}")
        s[STACK] = tuple(stack)
        res.append(s)
        need(type(nexts[i]) is list, f"next {i}: no list")
        for j in nexts[i]:
            need(type(j) is int and 0 <= j < len(states), f"next {i}: there is no state {j!r}")
    return res


def flatten(table, name):
    need(type(table) is dict, f"{name} is not an object")
    for to, row in table.items():
        need(type(row) is dict, f"{name} {to}: not an object")
    return {(to, key): entry for to, row in table.items() for key, entry in row.items()}


def compare(name, given, right):
    for key in sorted(right.keys() | given.keys()):
        where = f"{name} {' from '.join(key) if type(key) is tuple else key}"
        need(key in given, f"{where}: missing, should be {right.get(key)}")
        need(key in right, f"{where}: {given[key]} is given, but there is no such entry")
        need(given[key] == right[key], f"{where}: {given[key]} is given, should be {right[key]}")


def check_times(given, right):
    def same_keys(part, names, name):
        need(type(part) is dict, f"{name} is not an object")
        for key in set(names) ^ part.keys():
            raise Reject(f"{name}: {'missing' if key in names else 'unknown'} table {key!r}")

    same_keys(given, (*TABLES, "clocks", "lane"), "times")
    same_keys(given["clocks"], TABLES[:3], "clocks")
    for name in TABLES:
        compare(name, flatten(given[name], name), right[name])
    for name in TABLES[:3]:
        compare(f"clocks {name}", flatten(given["clocks"][name], name), right["clocks"][name])
    need(given["lane"] == right["lane"], f"lane: {given['lane']} is given, should be {right['lane']}")


def analyse(cert):
    """Everything except the comparison of polls and times. Returns the program, the times and the graph."""
    check_shape(cert)
    states, nexts = check_states(cert), cert["next"]
    prog = Program(cert, states)
    start = [prog.cfg["entry"], 0, M16, 0, M16, 0, M32, 0, 0, M32, 0, 0, 0, 0, (), 0, M16, 0, 0, 255, 0, 255]
    for a in prog.cells:
        start += prog.words[a - prog.base], M32
    need(covered(start, states[:1], [MAX_SPLITS]), "state 0 does not cover the start")
    out, ends, run = [], {}, prog.run
    for i, (s, row) in enumerate(zip(states, nexts)):
        try:
            outs = run[s[PC]](s)
            if len(outs) == 1:
                o, kind = outs[0]
                if o is None:                # HALT: nothing follows, but its side-set can be an edge
                    ends[i], outs = [kind], []
                elif len(row) == 1 and o == states[row[0]]:
                    out.append(((row[0], kind),))
                    continue
            out.append(check_step(outs, row, states))
        except Reject as e:
            raise Reject(f"state {i} at address {s[PC]}: {e}") from None
    return prog, Times(prog, states, out, ends), out


def check(cert):
    """Raises Reject with the first reason, or returns a few numbers about the certificate."""
    try:
        prog, times, out = analyse(cert)
        need(type(cert["polls"]) is dict, "polls is not an object")
        compare("polls", cert["polls"], times.polls)
        check_times(cert["times"], times.tables)
    except Reject:
        raise
    except Exception as e:                   # a file of a strange form is a wrong file
        raise Reject(f"{type(e).__name__}: {e}") from e
    return {"states": len(out), "transitions": sum(map(len, out)), "polls": len(times.polls),
            "loose_stores": len(prog.loose_used)}


def main(paths):
    gc.disable()                             # there are no cycles of objects to free, and the lists are many
    bad = 0
    for path in paths:
        name = path
        try:
            try:
                with gzip.open(path, "rt", encoding="utf-8") as f:
                    cert = json.load(f)
            except Exception as e:
                raise Reject(f"cannot be read: {type(e).__name__}: {e}") from e
            if type(cert) is dict and type(cert.get("program")) is str:
                name = cert["program"]
            info = check(cert)
            loose = f", {info['loose_stores']} loose stores" if info["loose_stores"] else ""
            print(f"accept {name}, {info['states']} states{loose}", flush=True)
        except Reject as e:
            bad += 1
            print(f"reject {name}: {e}", flush=True)
        cert = None
        gc.collect()
    return 1 if bad or not paths else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
