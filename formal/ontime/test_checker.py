"""Tests of checker.py. Written from docs/isa.md, docs/architecture.md and format.md alone, as the checker was.

Three certificates have their times worked out by hand and written as numbers. The others come from a small
explorer below, which uses the checker's own step function: they show that good files pass and damaged ones do not.
"""
import copy
import gzip
import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import checker as ck  # noqa: E402

CONFIG = dict(entry=0, wrap_bottom=0, wrap_top=1023, div=256, out_right=1, in_right=1, pull_bits=32, push_bits=32,
              autopull=0, autopush=0, side_base=0, side_count=0, out_base=0, in_base=0)
PIN0 = [{"pad": "P0", "src": 0, "oe": None, "od": False}]


# A word of each kind, from the tables in isa.md.

def w(op, operands=0, delay=0, side=None):
    return ck.OPS.index(op) << 27 | delay << 22 | (0 if side is None else 1 << 21 | side << 18) | operands


def jmp(cond, addr, idx=0, op="jmp", **k):
    return w(op, ck.CONDS.index(cond) << 13 | idx << 10 | addr, **k)


def set_pins(mask, value, dirs=0, **k):
    return w("set", dirs << 16 | mask << 8 | value, **k)


def set_reg(r, v, **k):
    return w("set", (2 + "xy".index(r)) << 16 | v, **k)


def out(dst, n, **k):
    return w("out", "pins pindirs x y null lane pc isr".split().index(dst) << 15 | n % 32, **k)


def in_(src, n, **k):
    return w("in", "pins x y null lane crc osr cycles".split().index(src) << 15 | n % 32, **k)


def mov(dst, src, how=0, **k):
    dst = "pins pindirs x y isr osr pc tmo lsel".split().index(dst)
    return w("mov", dst << 14 | "pins x y null isr osr status cycles lane".split().index(src) << 10 | how << 8, **k)


def pull(block=1, **k):
    return w("pull", block << 17, **k)


def push(block=1, **k):
    return w("push", block << 17, **k)


def wait(src, idx=0, pol=1, limit=0, **k):
    return w("wait", limit << 17 | pol << 16 | "pin edge pattern flag lane ticks".split().index(src) << 12 | idx, **k)


def alu(op, dst, src, **k):
    reg = type(src) is str
    return w(op, "xy".index(dst) << 17 | reg << 16 | ("xy".index(src) if reg else src), **k)


def mem(op, reg, base, off, inc=0, **k):
    names = ("x y xy osr isr pc" if op == "ld" else "x y xy osr isr pins cycles").split()
    return w(op, names.index(reg) << 15 | ("abs", "x", "y").index(base) << 13 | inc << 12 | off, **k)


# A small explorer.

def outer(s):
    """A state as it stands in a file."""
    s = list(s)
    return s[:ck.STACK] + [list(s[ck.STACK])] + s[ck.STACK + 1:ck.CELLS] + [s[ck.CELLS:]]


def nested(table):
    res = {}
    for (to, key), entry in table.items():
        res.setdefault(to, {})[key] = entry
    return res


def explore(words, code=None, pads=PIN0, constants=(), cells=(), loose=(), limit=20000, **config):
    """A certificate with one state for each outcome. `code` is the number of words that are instructions."""
    cfg = {**CONFIG, **config}
    cert = dict(program="test", base=0, words=words, config=cfg, pads=pads, filters=[0] * 8, cells=list(cells),
                constants=list(constants), loose_stores=list(loose), states=[], next=[], polls={}, times={})
    prog = ck.Program(cert, [[pc] for pc in range(code or len(words))])
    first = [cfg["entry"], 0, 65535, 0, 65535, 0, ck.M32, 0, 0, ck.M32, 0, 0, 0, 0, (), 0, 65535, 0, 0, 255, 0, 255]
    for a in cells:
        first += words[a], ck.M32
    states, at, nexts = [first], {tuple(first): 0}, []
    for s in states:
        row = []
        for o, _ in prog.run[s[0]](s):
            if o is not None:
                if tuple(o) not in at:
                    at[tuple(o)] = len(states)
                    states.append(o)
                    assert len(states) < limit
                if at[tuple(o)] not in row:
                    row.append(at[tuple(o)])
        nexts.append(row)
    cert["states"], cert["next"] = [outer(s) for s in states], nexts
    _, times, _ = ck.analyse(cert)
    tables = dict(times.tables)
    cert["polls"] = times.polls
    cert["times"] = {**{n: nested(tables[n]) for n in ck.TABLES}, "lane": tables["lane"],
                     "clocks": {n: nested(t) for n, t in tables["clocks"].items()}}
    return json.loads(json.dumps(cert))


UART = [set_pins(1, 1, dirs=1, side=1), pull(side=1), set_reg("x", 7, side=0, delay=1), out("pins", 1),
        jmp("x--", 3), w("nop", side=1)]
UART_CONFIG = dict(wrap_bottom=1, wrap_top=5, side_count=1, pull_bits=8, div=384)
UART_PADS = [{"pad": "TX", "src": 0, "oe": 0, "od": False}]
POLL = [set_reg("x", 5), mov("tmo", "x"), jmp("!pin", 2, delay=1), set_pins(1, 1, delay=2),
        wait("pin", 1, limit=1), set_pins(1, 0), jmp("always", 2)]
LANE = [set_reg("x", 5), mov("tmo", "x"), out("lane", 8), wait("pin", limit=1), w("lane", 3 << 15, delay=3),
        jmp("always", 2)]


def same(times):
    """Clocks at a divider of 1.0."""
    return {n: {a: {b: [e and 4 * e for e in t] for b, t in row.items()} for a, row in times[n].items()}
            for n in ck.TABLES[:3]}


def by_hand(words, polls, times, **k):
    cert = explore(words, **k)
    cert["polls"], cert["times"] = polls, times
    return cert


def uart():
    """isa.md section 6, one tick is half a bit. The pull completes at 0. The start bit begins at 1, the data bits at
    3, 5, ... 17, the stop bit at 19, and the next pull comes at 20. The divider is 1.5 slots for a tick."""
    return by_hand(UART, {}, {
        "since_wait": {"0o": {"start": [0, 0]}, "2s": {"1": [1, 1]}, "3o": {"1": [3, 17]}, "5s": {"1": [19, 19]}},
        "since_last": {"0o": {"start": [0, 0]}, "2s": {"1": [1, 1]}, "3o": {"2s": [2, 2], "3o": [2, 2]},
                       "5s": {"3o": [2, 2]}},
        "arrive": {"1": {"start": [1, 1], "1": [20, 20]}},
        "take1": {"1": {"1": [20]}}, "take2": {"1": {"1": [40]}}, "give2": {}, "lane": [],
        "clocks": {
            "since_wait": {"0o": {"start": [0, 0]}, "2s": {"1": [4, 8]}, "3o": {"1": [16, 104]},
                           "5s": {"1": [112, 116]}},
            "since_last": {"0o": {"start": [0, 0]}, "2s": {"1": [4, 8]}, "3o": {"2s": [12, 12], "3o": [12, 12]},
                           "5s": {"3o": [12, 12]}},
            "arrive": {"1": {"start": [4, 8], "1": [120, 120]}}}}, pads=UART_PADS, **UART_CONFIG)


def poll():
    """A loop on a pin, a pulse, and a wait with a timeout of 5. After the poll, the pin rises at 2, the wait comes at
    2 + 3, its end is followed by the falling edge at 1, and the poll comes again at 3."""
    times = {
        "since_wait": {"3o": {"2": [2, 2]}, "5o": {"4": [1, 1], "4!": [1, 1]}},
        "since_last": {"3o": {"2": [2, 2]}, "5o": {"4": [1, 1], "4!": [1, 1]}},
        "arrive": {"2": {"start": [2, 2], "2": [2, 2], "4": [3, 3], "4!": [3, 3]}, "4": {"2": [5, 5]}},
        "take1": {}, "take2": {}, "give2": {}, "lane": []}
    return by_hand(POLL, {"2": ["pin", 2]}, {**times, "clocks": same(times)})


def lane():
    """From `out lane` to `crc emit`: 1 tick, then the wait, 1 to 5 + 1 ticks. Back: 1 + 3 ticks and the jump."""
    times = {
        "since_wait": {}, "since_last": {}, "take1": {}, "take2": {}, "give2": {},
        "arrive": {"2": {"start": [2, 2], "4": [5, 5]}, "3": {"2": [1, 1]}, "4": {"3": [1, 1], "3!": [1, 1]}},
        "lane": [[2, 4, 8, 7], [4, 2, 0, 5]]}
    return by_hand(LANE, {}, {**times, "clocks": same(times)})


@pytest.mark.parametrize("make", [uart, poll, lane])
def test_times_by_hand(make):
    assert ck.check(make())["loose_stores"] == 0


# The step function, one instruction at a time. Places of a state that are not named stay as they were.

PLACE = dict(pc=0, xv=1, xk=2, yv=3, yk=4, ov=5, ok=6, on=7, iv=8, ik=9, **{"in": 10}, z=11, c=12, t=13, stack=14,
             mv=15, mk=16, ls=17, pv=18, pk=19, ev=20, ek=21, c0=22, k0=23, c1=24, k1=25)
F16, F32 = 0xFFFF, 0xFFFFFFFF
WORDS = [0] * 40
WORDS[30:33] = [0x12345678, 0xAABB0005, 7]


def state(**known):
    s = [0, 0, F16, 0, F16, 0, F32, 0, 0, F32, 0, 0, 0, 0, (), 0, F16, 0, 0, 255, 0, 255, 0, F32, 0, F32]
    for name, v in known.items():
        s[PLACE[name]] = v
    return s


STEPS = [
    (alu("add", "x", 1), dict(xv=F16), [dict(xv=0, z=1, c=1)]),
    (alu("add", "x", 1), dict(xv=0, xk=F16 - 1), [dict(xv=0, xk=F16, z=1, c=0), dict(xv=0, xk=F16 - 3, z=0)]),
    (alu("sub", "x", "y"), dict(xv=3, yv=5), [dict(xv=F16 - 1, z=0, c=0)]),
    (alu("cmp", "x", 5), dict(xk=0), [dict(xv=5, xk=F16, z=1, c=1), dict(z=0, c=2)]),
    (alu("cmp", "x", 5), dict(xv=8, xk=8), [dict(z=0, c=1)]),
    (alu("and", "x", 3), dict(xk=0), [dict(xv=0, xk=F16, z=1), dict(xk=F16 - 3, z=0)]),
    (alu("or", "x", 3), dict(xk=0), [dict(xv=3, xk=3, z=0)]),
    (alu("xor", "x", "x"), dict(xv=9), [dict(xv=0, z=1)]),
    (alu("shl", "x", 1), dict(xv=0x8001), [dict(xv=2, z=0, c=1)]),
    (alu("shl", "x", 16), dict(xv=1), [dict(xv=0, z=1, c=1)]),
    (alu("shr", "x", 17), dict(xv=F16, c=1), [dict(xv=0, z=1, c=0)]),
    (alu("shr", "x", 2), dict(xv=2, c=0), [dict(xv=0, z=1, c=1)]),
    (alu("shl", "x", "y"), dict(xv=1, yk=F16 - 1), [dict(xv=0, xk=0, z=2, c=2)]),
    (jmp("x--", 20), dict(xk=F16 - 8), [dict(xv=F16, xk=F16), dict(pc=20, xv=7, xk=F16)]),
    (jmp("!y", 20), dict(yv=2), [dict()]),
    (jmp("x!=y", 20), dict(xv=1, xk=1, yv=2, yk=2), [dict(xv=3, xk=3, yv=3, yk=3), dict(pc=20)]),
    (jmp("x--", 0, delay=1), dict(xv=9), [dict(xv=F16)]),
    (jmp("!osre", 20), {"on": -1}, [{"on": 0}, {"pc": 20}]),
    (jmp("c", 20), dict(c=2), [dict(c=0), dict(c=1, pc=20)]),
    (jmp("always", 20, op="call"), {}, [dict(pc=20, stack=(1,))]),
    (jmp("txe", 20, op="call"), dict(stack=(4, 5)), [dict()]),
    (jmp("always", 0, op="ret"), dict(stack=(4, 5)), [dict(pc=5, stack=(4,))]),
    (jmp("always", 0, op="ret"), {}, []),
    (out("x", 4), dict(ov=0xABCD, on=8), [dict(xv=0xD, ov=0xABC, on=4)]),
    (out("isr", 0), dict(ov=0xABCD, on=8), [dict(iv=0xABCD, ov=0, on=0, **{"in": 32})]),
    (out("pins", 9), dict(ov=0x1A4, ok=F32 - 1, on=32), [dict(ov=0, ok=F32, pv=0xA4, pk=254, on=23)]),
    (out("pc", 2), dict(ov=16, ok=F32 - 1), [dict(pc=0, ov=4, ok=F32), dict(pc=1, ov=4, ok=F32)]),
    (in_("x", 8), dict(xv=0x1AB, iv=0x100), [dict(iv=0xAB000001, **{"in": 8})]),
    (in_("pins", 9), {}, [dict(ik=(F32 >> 9) | 1 << 31, **{"in": 9})]),
    (in_("null", 31), {"in": 2}, [{"in": 32}]),
    (mov("x", "y", 1), dict(yv=1, yk=3), [dict(xv=2, xk=3)]),
    (mov("isr", "x", 2), dict(xv=1, **{"in": 5}), [dict(iv=1 << 31, **{"in": 0})]),
    (mov("x", "status"), dict(z=1, c=2), [dict(xv=9, xk=13)]),
    (mov("lsel", "x"), dict(xv=3), [dict(ls=1)]),
    (mov("pins", "x"), dict(xv=0x1FF), [dict(pv=255)]),
    (pull(0), dict(ov=3, on=7), [dict(ov=0, ok=0, on=32), dict(ov=3, on=0)]),
    (push(0), {"iv": 3, "in": 7}, [{"iv": 0, "in": 0}]),
    (wait("flag", limit=1), dict(t=2), [dict(t=0), dict(t=1)]),
    (wait("ticks", limit=1), dict(xv=3, mv=3), [dict(t=0)]),
    (wait("ticks", limit=1), dict(xv=4, mv=3), [dict(t=1)]),
    (w("lane", 1), {}, [dict(ls=1)]),
    (mem("ld", "x", "x", 30, 1), dict(xv=0), [dict(xv=0x5678)]),
    (mem("ld", "xy", "y", 30, 1), dict(yv=0, yk=F16 - 1),
     [dict(xv=0x5678, yv=0x1234, yk=F16), dict(xv=5, yv=0xAABB, yk=F16)]),
    (mem("ld", "osr", "y", 30, 1), dict(yv=0, yk=F16 - 1),
     [dict(ov=0x12345678, yv=1, yk=F16, on=32), dict(ov=0xAABB0005, yv=2, yk=F16, on=32)]),
    (mem("ld", "osr", "y", 32), dict(yv=0, yk=F16 - 1), [dict(ok=0, yk=F16 - 1, on=32)]),
    (mem("ld", "pc", "abs", 32), {}, [dict(pc=7)]),
    (mem("ld", "y", "abs", 35), dict(c0=0x50, k0=0xF0), [dict(yv=0x50, yk=0xF0)]),
    (mem("st", "xy", "abs", 35), dict(xv=1, yk=0), [dict(c0=1, k0=F16)]),
    (mem("st", "x", "x", 35, 1), dict(xv=1), [dict(c1=1, xv=2)]),
    (mem("st", "pins", "abs", 36), {}, [dict(k1=F32 - 255)]),
    (mem("st", "isr", "y", 35), dict(yk=F16 - 1), [dict(k0=0, k1=0)]),
    (w("-"), {}, []),
    (w("evt", 3 << 16), {}, []),
    (w("evt", 1), {}, [dict()]),
]


@pytest.mark.parametrize("word, before, after", STEPS)
def test_one_step(word, before, after):
    cert = dict(base=0, words=[word] + WORDS[1:], config=CONFIG, pads=[], constants=[30, 31, 32], cells=[35, 36],
                loose_stores=[])
    got = [o for o, _ in ck.Program(cert, [[0]]).run[0](state(**before))]
    want = [state(**{**before, "pc": 1, **a}) for a in after]
    assert sorted(got) == sorted(want)


def random_word(rng):
    op = rng.choice([o for o in ck.OPS if o not in "-"])
    return ck.OPS.index(op) << 27 | rng.getrandbits(27)


def random_state(rng, pc, cells):
    s = [pc]
    for width in (16, 16, 32, None, 32, None):
        if width is None:
            s.append(rng.choice((-1, 0, 1, 8, 16, 31, 32)))
        else:
            k = rng.getrandbits(width) | rng.choice((0, (1 << width) - 1, rng.getrandbits(width)))
            s += [rng.getrandbits(width) & k & rng.choice((0, 7, F32)), k]
    s += [rng.randrange(3) for _ in range(3)] + [tuple(rng.randrange(1024) for _ in range(rng.randrange(3)))]
    k = rng.choice((F16, rng.getrandbits(16)))
    s += [rng.getrandbits(16) & k, k, rng.randrange(3)]
    for width in (8, 8, *[32] * cells):
        k = rng.getrandbits(width)
        s += [rng.getrandbits(width) & k, k]
    return s


def member(rng, s):
    """One engine state that fits an abstract one."""
    s = s[:]
    for v in (ck.XV, ck.YV, ck.OV, ck.IV, ck.MV, ck.PV, ck.EV, *range(ck.CELLS, len(s), 2)):
        full = F32 if v in (ck.OV, ck.IV) or v >= ck.CELLS else 255 if v in (ck.PV, ck.EV) else F16
        s[v], s[v + 1] = s[v] | rng.getrandbits(32) & full & ~s[v + 1] & rng.choice((0, F32)), full
    for q in (ck.Z, ck.C, ck.T, ck.LSEL):
        s[q] = rng.randrange(2) if s[q] == 2 else s[q]
    for q in (ck.ON, ck.IN):
        s[q] = rng.randrange(33) if s[q] < 0 else s[q]
    return s


def test_outcomes_hold_for_every_member():
    """What one engine state does is among the outcomes of every abstract state that it fits."""
    rng, done = random.Random(1), 0
    for _ in range(20000):
        cfg = {name: rng.choice(allowed) for name, allowed in ck.CONFIG.items()}
        words = [random_word(rng)] + [rng.getrandbits(32) for _ in range(1023)]
        cert = dict(base=0, words=words, config=cfg, pads=[], cells=[3, 4, 5], loose_stores=[0],
                    constants=rng.choice(([], range(6, 1024))))
        run = ck.Program(cert, [[0]]).run[0]
        s = random_state(rng, 0, 3)
        try:
            outs = [o for o, _ in run(s) if o]
        except ck.Reject:
            continue
        one = member(rng, s)
        if words[0] >> 27 == 14 and words[0] >> 13 & 3:      # the assumption of a loose store: it hits no cell
            reg = ck.XV if words[0] >> 13 & 3 == 1 else ck.YV
            if (one[reg] + words[0]) % 1024 in range(6):
                continue
        for o, _ in run(one):
            # A lost count of -1 may be too wide, but not too narrow.
            assert not o or ck.covered(o, outs, [1000]), (hex(words[0]), s, one, o)
            done += 1
    assert done > 15000


def test_cover_by_several_states():
    o = state(xk=F16 - 3, z=2, on=-1)
    parts = [state(xv=x, z=z, on=-1) for x in range(4) for z in range(2)]
    assert ck.covered(o, parts, [1000])
    assert not ck.covered(o, parts[1:], [1000])
    counts = [state(xk=F16 - 3, z=2, on=n) for n in range(33)]
    assert ck.covered(o, counts, [1000])
    assert not ck.covered(o, counts[:-1], [1000])
    assert ck.covered(state(k0=0), [state(k0=1, c0=1), state(k0=1)], [1000])
    assert not ck.covered(state(k0=0), [state(k0=1, c0=1), state(k0=3)], [1000])


def test_times_on_random_graphs():
    """The fast search against the plain one: all ways up to a length behind which only cycles can be."""
    rng = random.Random(2)
    for _ in range(300):
        n = rng.randrange(1, 9)
        ticks = [rng.randrange(1, 6) for _ in range(5)]
        cut = [rng.random() < 0.2 for _ in ticks]
        ways = [tuple((rng.randrange(n), rng.randrange(5)) for _ in range(rng.choice((0, 1, 1, 2)))) for _ in range(n)]
        enter = {i: {rng.choice("ab"): (t := rng.randrange(4), t)} for i in range(n) if rng.random() < 0.4}
        got = ck.spread(ways, ticks, cut, [dict(enter[i]) if i in enter else None for i in range(n)],
                        ck.components(ways, cut))
        want = [{} for _ in range(n)]
        now = {(i, key, t, 0) for i, e in enter.items() for key, (t, _) in e.items()}
        for step in range(2 * n + 1):
            for i, key, t, _ in now:
                ck.put(want[i], key, t, t if step < n else ck.INF)
            now = {(j, key, t + ticks[k], 0) for i, key, t, _ in now for j, k in ways[i] if not cut[k]}
        small = [{key: (a, min(b, ck.INF)) for key, (a, b) in (x or {}).items()} for x in got]
        assert small == want


# Certificates of whole programs.

DATA = [set_reg("y", 0), mem("ld", "x", "y", 8, 1), alu("cmp", "y", 3), jmp("!z", 1), pull(0), jmp("osre", 4),
        out("pins", 8), jmp("always", 0), 11, 22, 33]
CELL = [mem("ld", "y", "abs", 8), alu("xor", "y", 1), mem("st", "y", "abs", 8), jmp("!y", 6), set_pins(1, 1, delay=3),
        jmp("always", 0), set_pins(1, 0), jmp("always", 0), 0]
GIVE = [in_("pins", 8), jmp("rxf", 1), push(0), wait("edge"), in_("pins", 8), push(1, delay=2), jmp("always", 0)]
GOOD = {
    "counted loop": (explore, [set_reg("x", 99), jmp("x--", 1, delay=4), set_pins(1, 1), jmp("!pin", 2),
                              w("halt")], {}),
    "pull noblock": (explore, [pull(0), jmp("osre", 0), out("pins", 8), jmp("txe", 3), jmp("always", 0)], {}),
    "timed wait": (explore, [set_reg("x", 9), mov("tmo", "x"), wait("edge", 2, limit=1, delay=1), jmp("t", 2),
                             set_pins(1, 1), wait("ticks"), set_pins(1, 0), jmp("always", 2)], {}),
    "table": (explore, DATA, dict(code=8, constants=[8, 9, 10])),
    "cell": (explore, CELL, dict(code=8, cells=[8])),
    "gives": (explore, GIVE, {}),
    "subroutine": (explore, [jmp("always", 3, op="call"), set_pins(1, 1), jmp("always", 0), set_pins(1, 0),
                             jmp("always", 0, op="ret", delay=2)], {}),
    "autopull": (explore, [out("pins", 8), jmp("always", 0)], dict(autopull=1, pads=UART_PADS)),
    "loose store": (explore, [in_("pins", 8), mov("y", "isr"), mem("st", "isr", "y", 8), jmp("always", 0)],
                    dict(in_right=0, loose=[2])),
}


@pytest.mark.parametrize("name", GOOD)
def test_good(name):
    make, words, more = GOOD[name]
    info = ck.check(make(words, **more))
    assert info["loose_stores"] == (name == "loose store")


def test_counted_loop_and_halt():
    make, words, more = GOOD["counted loop"]
    cert = make(words, **more)
    assert cert["times"]["since_wait"]["2o"]["start"] == [501, 501]          # 1 + 100 * 5
    # The first `set pins` is an edge. The later ones write a 1 over a 1, so the loop on the pin is a quiet one.
    assert cert["polls"] == {"3": ["pin", 2]}
    assert cert["times"]["since_wait"]["2o"] == cert["times"]["since_last"]["2o"] == {"start": [501, 501]}


def test_fifo_tables():
    _, words, more = GOOD["gives"]
    cert = explore(words, **more)
    # From push 5 [2]: jmp at 3, in at 4, jmp rxf at 5, push 2 at 6, wait, in, push 5 at 9.
    # From push 2: wait, in, push 5 at 3, and the jump on rxf 5 later.
    assert cert["times"]["give2"] == {"5": {"5": [9]}, "1": {"2": [8]}}
    times = explore(GOOD["pull noblock"][1])["times"]
    # After a pull the next ask is 2 ticks away over `jmp osre`, or the jump on txe behind it, 3 ticks away.
    assert times["take1"] == {"0": {"0": [2]}, "3": {"0": [3]}}
    assert times["take2"] == {"0": {"0": [4]}, "3": {"0": [5]}}


def test_memory_poll():
    """Again behind a zero: 1 tick and the load of 2. Else over both edges: 1 + 1 + 1 + 1 + 2."""
    words = [mem("ld", "x", "abs", 5), jmp("!x", 0), set_pins(1, 1), set_pins(1, 0), jmp("always", 0), 0]
    cert = explore(words, code=5)
    assert cert["polls"] == {"1": ["memory", 3]}
    assert cert["times"]["arrive"] == {"1": {"start": [2, 2], "1": [3, 6]}}


# Damage. Each takes the certificate of the UART or of the poll, changes one thing, and has to be found.

def at(cert, pc, n=0):
    return [i for i, s in enumerate(cert["states"]) if s[0] == pc][n]


def put(cert, *path):
    *path, last, v = path
    for p in path:
        cert = cert[p]
    cert[last] = v


DAMAGE = {
    "a next state is missing": (poll, lambda c: c["next"][at(c, 4)].pop()),
    "a next state too many": (uart, lambda c: c["next"][1].append(0)),
    "a state knows too much": (uart, lambda c: c["states"][at(c, 3, 1)].__setitem__(slice(18, 20), [0, 255])),
    "a register is wrong": (uart, lambda c: put(c, "states", at(c, 3, 3), 1, 9)),
    "a count is wrong": (uart, lambda c: put(c, "states", at(c, 3, 3), 7, 9)),
    "a flag is wrong": (poll, lambda c: put(c, "states", at(c, 5), 13, 1)),
    "the start is not covered": (uart, lambda c: put(c, "states", 0, 1, 1)),
    "a value bit that is not known": (uart, lambda c: put(c, "states", at(c, 2), 6, F32 - 1) or
                                      put(c, "states", at(c, 2), 5, 1)),
    "a mask is too wide": (uart, lambda c: put(c, "states", 1, 2, 1 << 16)),
    "a count out of range": (uart, lambda c: put(c, "states", 1, 7, 33)),
    "a state is short": (uart, lambda c: c["states"][2].pop()),
    "an entry is a fraction": (uart, lambda c: put(c, "states", 1, 1, 0.0)),
    "an index out of range": (uart, lambda c: put(c, "next", 1, [999])),
    "a negative index": (uart, lambda c: put(c, "next", 0, [-1])),
    "next is short": (uart, lambda c: c["next"].pop()),
    "a delay is changed": (uart, lambda c: put(c, "words", 2, UART[2] ^ 1 << 22)),
    "the program is cut": (uart, lambda c: c["words"].pop()),
    "the divider is changed": (uart, lambda c: put(c, "config", "div", 256)),
    "the side-set is off": (uart, lambda c: put(c, "config", "side_count", 0)),
    "a config key is missing": (uart, lambda c: c["config"].pop("entry")),
    "an unknown config key": (uart, lambda c: put(c, "config", "speed", 1)),
    "the pad is open drain": (uart, lambda c: put(c, "pads", 0, "od", True)),
    "a longest time is wrong": (uart, lambda c: put(c, "times", "since_wait", "3o", "1", 1, 15)),
    "a shortest time is wrong": (uart, lambda c: put(c, "times", "since_last", "5s", "3o", 0, 1)),
    "a time is missing": (uart, lambda c: c["times"]["arrive"]["1"].pop("start")),
    "a time too many": (uart, lambda c: put(c, "times", "since_wait", "4o", {"1": [4, 18]})),
    "a take time is wrong": (uart, lambda c: put(c, "times", "take2", "1", "1", [41])),
    "a clock is wrong": (uart, lambda c: put(c, "times", "clocks", "since_wait", "2s", "1", [4, 4])),
    "a poll is missing": (poll, lambda c: c["polls"].clear()),
    "a period is wrong": (poll, lambda c: put(c, "polls", "2", 1, 3)),
    "a kind is wrong": (poll, lambda c: put(c, "polls", "2", 0, "flag")),
    "a lane time is wrong": (lane, lambda c: put(c, "times", "lane", 0, 3, 2)),
    "times is a list": (uart, lambda c: put(c, "times", [])),
    "states hold null": (uart, lambda c: put(c, "states", 3, None)),
}


@pytest.mark.parametrize("name", DAMAGE)
def test_damaged(name):
    make, damage = DAMAGE[name]
    cert = copy.deepcopy(make())
    ck.check(cert)
    damage(cert)
    with pytest.raises(ck.Reject):
        ck.check(cert)


def test_damaged_stores_and_tables():
    store = explore(*GOOD["loose store"][1:2], **GOOD["loose store"][2])
    with pytest.raises(ck.Reject, match="loose_stores"):
        ck.check({**store, "loose_stores": []})
    cell = explore(*GOOD["cell"][1:2], **GOOD["cell"][2])
    with pytest.raises(ck.Reject):
        ck.check({**cell, "words": CELL[:8] + [1]})
    with pytest.raises(ck.Reject, match="also in constants"):
        ck.check({**cell, "constants": [8]})
    table = explore(*GOOD["table"][1:2], **GOOD["table"][2])
    with pytest.raises(ck.Reject):
        ck.check({**table, "constants": [8, 9]})


def test_any_form_is_a_reject():
    """Random damage to the file never ends in another exception."""
    rng = random.Random(3)
    good = poll()
    for _ in range(400):
        cert = copy.deepcopy(good)
        part = cert
        while True:
            keys = list(part) if type(part) is dict else range(len(part))
            key = rng.choice(list(keys)) if keys else None
            if key is None or type(part[key]) not in (dict, list) or rng.random() < 0.2:
                break
            part = part[key]
        if key is not None:
            part[key] = rng.choice((None, "x", -1, 1 << 40, [], {}, [[]], 2.5, True))
        try:
            ck.check(cert)
        except ck.Reject:
            pass


def test_command_line(tmp_path, capsys):
    good, bad = uart(), uart()
    bad["polls"]["3"] = ["pin", 1]
    for name, cert in (("good", good), ("bad", bad)):
        with gzip.open(tmp_path / f"{name}.json.gz", "wt") as f:
            json.dump({**cert, "program": name}, f)
    (tmp_path / "none.json.gz").write_bytes(b"no file")
    paths = [str(tmp_path / f"{n}.json.gz") for n in ("good", "bad", "none")]
    assert ck.main(paths[:1]) == 0
    assert ck.main(paths) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"accept good, {len(good['states'])} states"
    assert lines[2].startswith("reject bad: polls 3") and lines[3].startswith("reject ")
