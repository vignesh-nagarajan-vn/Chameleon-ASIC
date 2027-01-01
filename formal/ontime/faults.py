"""Planted faults: does the explorer's answer change when a program changes, and does the checker see it?

    python3 formal/ontime/faults.py            # all faults of the plan, writes faults.json
    python3 formal/ontime/faults.py --short    # some of the faults in faults.json again, for CI
    python3 formal/ontime/faults.py --try      # only programs/_template and the small programs below, writes nothing

Every fault is chosen by a rule from a fixed seed (rules.md). A fault that nobody notices gets its
explanation from this file: a category, and what runs on the golden model and the checker's own steps show.
"""

import argparse
import copy
import json
import multiprocessing
import os
import random
import re
import sys
import time
from collections import Counter

import library
import checker
import explorer
import timing
from explorer import isa
from chameleon import asm
from chameleon import model as golden

SEED = 'ontime faults 1'
PROGRAMS, CERTIFICATES = 300, 100       # faults of each group
MOST_STATES = 1000                      # a program with a larger certificate is left out
TICKS, LONG_TICKS = 3000, 40000         # length of a run, and of one more try if the change was not reached
RUNS = 4                                # scripts made for the old program, and as many for the new one
SHORT = {'states': 200, 'programs': 40, 'certificates': 30}

M16, M32 = 0xFFFF, 0xFFFFFFFF
TABLES = ('since_wait', 'since_last', 'arrive', 'take1', 'take2', 'give2')


_words = {}


def decode(w):
    """isa.decode, once for each word. Nobody changes the result."""
    if w not in _words:
        _words[w] = isa.decode(w)
    return _words[w]


# ------------------------------------------------------------------ programs

class Program:
    """A program with the settings of chosen.json."""

    def __init__(self, key, setup, words, base, lines, code, shared=()):
        self.key, self.words, self.base, self.lines = key, words, base, lines
        self.code = code                        # addresses of instructions, without .word
        self.shared = sorted(shared)            # words that another program stores to
        self.config, self.pads = library.config(setup), library.pads(setup)
        self.filters = setup['filters']
        self.input_from = setup.get('input_from')
        self.tx = [w for w in setup.get('tx') or [] if isinstance(w, int)]
        self.memory = {int(a, 0) if isinstance(a, str) else a: w for a, w in (setup.get('memory') or {}).items()}

    def explore(self, words=None, config=None, pads=None):
        cert, _, _ = explorer.certificate(self.key, words or self.words, self.base, config or self.config,
                                          self.pads if pads is None else pads, self.filters, shared=self.shared)
        return json.loads(json.dumps(cert))

    def timing(self, cert):
        return timing.Timing(cert, self.lines, self.input_from)


def instructions(text, lines):
    """Addresses whose source line is not a .word."""
    src = text.split('\n')
    return [a for a, n in sorted(lines.items()) if not re.match(r'\s*([\w.]+:\s*)*\.word\b', src[n - 1])]


def from_library():
    """{key: Program} of all programs that the rule lets in."""
    chosen, known = library.read('chosen.json'), library.read('library.json')
    pool = {}
    for key in sorted(chosen):
        r = known.get(key)
        if not r or 'open' in r or r['states'] > MOST_STATES or r['widened']:
            continue
        p, words, lines = library.image(key, chosen[key])
        with open(os.path.join(library.ROOT, 'programs', key.split('#')[0]), encoding='utf-8') as f:
            code = instructions(f.read(), lines)
        pool[key] = Program(key, chosen[key], words, p.base, lines, code, r['shared'])
    return pool


SMALL = {
    'answer': ("""
.program answer
.side_set 1
    set y, 20
    mov tmo, y
.wrap_target
    wait 0 pin 1 side 0
    wait 1 edge 1 timeout side 0 [2]
    jmp t, late
    set pins, 2, 2 side 1 [3]
    in pins, 4
    push noblock
    set pins, 2, 0
    jmp again
late:
    evt sig 1
    jmp flag 2, again
    set pins, 2, 2 [7]
    set pins, 2, 0
again:
    nop
.wrap
    set x, 3
""", {}),
    'count': ("""
.program count
    pull block
    out x, 3
    mov y, x
    add y, 1
    ld osr, [y + table]
next:
    out pins, 2 [1]
    cmp x, 5
    jmp z, same
    nop [1]
same:
    jmp x--, next
    ld x, [total]
    add x, 1
    st x, [total]
    set pins, 1, 0
    mov isr, x
    push block
    jmp pin 0, more
    set pins, 1, 1
more:
    set pins, 1, 0
total:
    .word 0
table:
    .word 0x12345678
    .word 0x0F0F0F0F
    .word 0xFFFFFFFF
    .word 1
    .word 2
    .word 3
    .word 4
    .word 5
    .word 6
""", {'wrap_top': 18}),
    'bits': ("""
.program bits
.side_set 1
    set x, 7 side 1
bit:
    out pins, 1 side 0 [1]
    in pins, 1 side 1
    jmp x--, bit side 1
    jmp txe, rest
    set y, 3
    jmp y--, 6
rest:
    set pindirs, 2, 2 [3]
    wait 1 flag 1 consume
    set pindirs, 2, 0
""", {'autopull': 1, 'autopush': 1, 'pull_bits': 8, 'push_bits': 8, 'out_base': 1, 'in_base': 2, 'div': 333}),
    'lane': ("""
.program lane
    lane crc reset tx
    set y, 2
    pull noblock
    jmp osre, idle
byte:
    out lane, 8
    jmp y--, byte
    lane crc emit
    set pins, 1, 1
    wait 1 lane 0 [2]
    set pins, 1, 0
idle:
    jmp !lane 3, idle
    call dark
    jmp 0
dark:
    set pins, 4, 4 [3]
    set pins, 4, 0
    ret
""", {'div': 256}),
}


def small_programs():
    """programs/_template and the programs above, with settings of their own."""
    pool = {}
    with open(os.path.join(library.ROOT, 'programs', '_template', 'protocol.cham'), encoding='utf-8') as f:
        sources = {'_template': (f.read(), {'pull_bits': 8, 'out_right': 0})}
    sources.update(SMALL)
    for key, (text, more) in sources.items():
        p = asm.assemble_one(text)
        cfg = dict(entry=0, wrap_bottom=p.wrap_bottom, wrap_top=p.wrap_top, div=384, out_right=1, in_right=1, pull_bits=32,
                   push_bits=32, autopull=0, autopush=0, side_base=0, side_count=p.side_count, out_base=0, in_base=0)
        cfg.update(more)
        pads = [{'pad': 'P%d' % k, 'src': k, 'oe': k if k == 1 and key == 'bits' else None, 'od': k == 3} for k in range(4)]
        lines = {p.base + i: n for i, n in enumerate(p.src_lines)}
        pool[key] = Program(key, {'config': cfg, 'pads': pads, 'filters': [0] * 8}, list(p.words), p.base, lines,
                            instructions(text, lines))
    return pool


# ------------------------------------------------------------------ changed programs

def other(d, **fields):
    """The word of a decoded instruction with some fields changed."""
    f = isa.operand_fields(d)
    top = {k: fields.pop(k, d[k]) for k in ('delay', 'ss_en', 'ss')}
    f.update(fields)
    return isa.encode(d['name'], f, **top)


def changes(kind, d, cfg):
    """[fields] that this kind of change can set in an instruction. Empty if the kind does not fit it."""
    n = d['name']
    if kind == 'delay longer by 1':
        return [{'delay': d['delay'] + 1}] if d['delay'] < isa.MAX_DELAY else []
    if kind == 'delay shorter by 1':
        return [{'delay': d['delay'] - 1}] if d['delay'] else []
    if kind == 'jump target moved by 1' and n in ('jmp', 'call'):
        return [{'addr': a} for a in (d['addr'] - 1, d['addr'] + 1) if 0 <= a < 1024]
    if kind == 'condition turned round' and n in ('jmp', 'call', 'ret') and 6 <= d['cond'] <= 19:
        return [{'cond': d['cond'] ^ 1}]
    if kind == 'block and noblock exchanged' and n in ('pull', 'push'):
        return [{'block': 1 - d['block']}]
    if kind == 'number of SET changed by 1' and n == 'set' and d['dst'] >= 2:
        return [{'imm': v} for v in (d['imm'] - 1, d['imm'] + 1) if 0 <= v <= M16]
    if kind == 'number of an ALU instruction changed by 1' and n in isa.ALU_OPS and not d['src_kind']:
        return [{'imm': v} for v in (d['imm'] - 1, d['imm'] + 1) if 0 <= v <= M16]
    if kind == 'side-set bit turned round' and d['ss_en']:
        return [{'ss': d['ss'] ^ 1 << i} for i in range(cfg['side_count'])]
    if kind == 'bit count of OUT or IN changed by 1' and n in ('out', 'in'):
        return [{'n': v % 32} for v in ((d['n'] or 32) - 1, (d['n'] or 32) + 1) if 1 <= v <= 32]
    if kind == 'level of WAIT turned round' and n == 'wait' and isa.WAIT_SRCS[d['src']] != 'ticks':
        return [{'pol': 1 - d['pol']}]
    return []


WORD_KINDS = ('delay longer by 1', 'delay shorter by 1', 'jump target moved by 1', 'condition turned round',
              'block and noblock exchanged', 'number of SET changed by 1', 'number of an ALU instruction changed by 1',
              'side-set bit turned round', 'bit count of OUT or IN changed by 1', 'level of WAIT turned round')
DIV_KIND, SWAP_KIND = 'DIV larger by 1/256', 'instruction exchanged with the next one'
KINDS = WORD_KINDS + (DIV_KIND, SWAP_KIND)


def sites(p, kind):
    """[(address, {address: new word})] of a kind in a program, in the order of the addresses."""
    res = []
    if kind == DIV_KIND:
        return [(None, {})] if 256 <= p.config['div'] < (1 << 24) - 1 else []
    for a in p.code:
        old = p.words[a - p.base]
        d = isa.decode(old)
        if d['illegal']:
            continue
        if kind == SWAP_KIND:
            new = p.words[a + 1 - p.base] if a + 1 in p.code else old
            if new != old and not isa.decode(new)['illegal']:
                res.append((a, {a: new, a + 1: old}))
            continue
        for fields in changes(kind, d, p.config):
            new = other(d, **fields)
            if new != old and not isa.decode(new)['illegal']:
                res.append((a, {a: new}))
    return res


def plan_programs(pool, count):
    """The changed programs: a program, a kind that fits it, a place, each by its own draw."""
    keys, seen, plan, n = sorted(pool), set(), [], 0
    while len(plan) < count and n < 100 * count:
        rng = random.Random('%s program %d' % (SEED, n))
        n += 1
        p = pool[rng.choice(keys)]
        kind = rng.choice([k for k in KINDS if sites(p, k)])
        a, new = rng.choice(sites(p, kind))
        mark = p.key, kind == DIV_KIND, tuple(sorted(new.items()))
        if mark in seen:
            continue
        seen.add(mark)
        plan.append({'draw': n - 1, 'program': p.key, 'kind': kind, 'address': a,
                     'new': {str(b): w for b, w in sorted(new.items())}})
    return plan


def changed(p, fault):
    """(words, config) of the changed program."""
    words, cfg = list(p.words), dict(p.config)
    for a, w in fault['new'].items():
        words[int(a) - p.base] = w
    if fault['kind'] == DIV_KIND:
        cfg['div'] += 1
    return words, cfg


# ------------------------------------------------------------------ what a user reads

def say(tm, names):
    """The tables that the explorer shows a user, as flat dicts. `names` gives an address its old name."""
    at = lambda s: str(names.get(int(s.rstrip('so!')), int(s.rstrip('so!')))) + s[len(s.rstrip('so!')):] if s != 'start' else s
    num = lambda a: names.get(a, a)
    t = tm.t
    edges = {'%s since %s' % (at(e), at(w)): r + t['clocks']['since_wait'][e][w] for e, row in t['since_wait'].items() for w, r in row.items()}
    return {
        'since_wait': edges,
        'deadlines': {'%s to %d from %d' % (d['table'], num(d['to']), num(d['from'])): [d['ticks'], d['clocks'], d['late']] for d in tm.deadlines()},
        'waits': {str(num(a)): [w['who'], w['how'], w['limit']] for a, w in tm.waits.items()},
        'polls': {str(num(int(a))): v for a, v in tm.cert['polls'].items()}}


def more(tm, names):
    """Tables of the certificate that are not in `say`."""
    at = lambda s: str(names.get(int(s.rstrip('so!')), int(s.rstrip('so!')))) + s[len(s.rstrip('so!')):] if s != 'start' else s
    t = tm.t
    res = {k: {'%s from %s' % (at(e), at(w)): r + t['clocks'][k][e][w] for e, row in t[k].items() for w, r in row.items()}
           for k in ('since_last', 'arrive')}
    res['lane'] = {'%d from %d' % (names.get(l, l), names.get(p, p)): [b, n] for p, l, b, n in t['lane']}
    return res


def differences(a, b):
    """{table: [number of entries that differ, the first of them in words]}"""
    res = {}
    for name in a:
        bad = [k for k in sorted(a[name].keys() | b[name].keys()) if a[name].get(k) != b[name].get(k)]
        if bad:
            k = bad[0]
            res[name] = [len(bad), '%s: %s before, %s after' % (k, a[name].get(k, 'no entry'), b[name].get(k, 'no entry'))]
    return res


# ------------------------------------------------------------------ runs on the golden model

class Script:
    """What the world does before each tick. Two programs that run with one script see the same world.

    A tick is [pins, flags, lane status, lane ready, data, push, pop]. `flags` is (set, clear), or a number
    that all flags are set to. Word number i for the engine is words(i)."""

    def __init__(self, seed, p):
        self.seed, self.ticks, self._words = seed, [], []
        self.rng = random.Random(seed + ' words')
        self.tx = p.tx
        m = random.Random(seed + ' memory')
        self.memory = [m.getrandbits(32) for _ in range(1024)]
        for a, w in p.memory.items():
            self.memory[a] = w

    def words(self, i):
        r = self.rng
        while len(self._words) <= i:
            k = r.randrange(6)
            self._words.append(r.choice(self.tx) if k < 3 and self.tx else r.getrandbits(32) if k < 4 else r.getrandbits(8 if k < 5 else 3))
        return self._words[i]

    def copy(self):
        s = copy.copy(self)
        s.ticks = [list(t) for t in self.ticks]
        return s


class Guide:
    """Writes a script while a program runs: mostly what its waits wait for, and turns towards the change."""

    GO, PUSH, POP, TURN = (0.9, 0.6, 0.3, 0.9), (0.9, 0.5, 0.9, 0.2), (0.9, 0.9, 0.3, 0.3), (0.03, 0.2, 0.5, 0.1)

    def __init__(self, seed, cert, targets):
        self.rng = random.Random(seed)
        style = self.rng.randrange(4)
        self.go, self.push, self.pop, self.turn = (q[style] for q in (self.GO, self.PUSH, self.POP, self.TURN))
        self.pins, self.lane = self.rng.getrandbits(8), self.rng.getrandbits(8)
        pcs, back = [s[0] for s in cert['states']], {}
        for i, row in enumerate(cert['next']):
            for j in row:
                back.setdefault(pcs[j], set()).add(pcs[i])
        self.far = {a: 0 for a in targets}
        todo = list(targets)
        for a in todo:
            for b in sorted(back.get(a, ())):
                if b not in self.far:
                    self.far[b] = self.far[a] + 1
                    todo.append(b)
        self.starve = False

    def walk(self, v):
        for k in range(8):
            if self.rng.random() < self.turn:
                v ^= 1 << k
        return v

    def choose(self, e, m):
        r = self.rng
        self.pins, self.lane = self.walk(self.pins), self.walk(self.lane)
        flags = r.getrandbits(8) if r.random() < self.turn / 4 else 0
        flags = (flags & r.getrandbits(8), flags)
        ready = r.random() < self.go
        d = decode(m.mem[e.pc])
        if not e.delay_left and not d['illegal']:
            put = lambda v, k, b: v | 1 << k if b else v & ~(1 << k)
            if d['name'] in ('jmp', 'call', 'ret') and isa.CONDS[d['cond']].strip('!') in ('pin', 'flag', 'lane'):
                near = self.far.get(d.get('addr'), 1 << 20), self.far.get(e._next_pc(), 1 << 20)
                take = near[0] < near[1] if near[0] != near[1] and r.random() < 0.75 else r.random() < 0.5
                b, k = take == (isa.CONDS[d['cond']][0] != '!'), d['idx']
                c = isa.CONDS[d['cond']].strip('!')
                if c == 'pin':
                    self.pins = put(self.pins, k, b)
                elif c == 'lane':
                    self.lane = put(self.lane, k, b)
                else:
                    flags = (1 << k, 0) if b else (0, 1 << k)
            elif d['name'] == 'wait':
                src, k, pol = isa.WAIT_SRCS[d['src']], d['arg'] & 7, d['pol']
                if not e.stalled:
                    self.starve = d['tmo_en'] and r.random() < 0.25         # let this one end by its timeout
                if self.starve:
                    pol = 1 - pol
                elif r.random() >= self.go:
                    src = None
                if src == 'pin' or src == 'edge':
                    self.pins = put(self.pins, k, pol if src == 'pin' or self.starve or (e.prev_in >> k & 1) != pol else 1 - pol)
                elif src == 'flag':
                    flags = (1 << k, 0) if pol else (0, 1 << k)
                elif src == 'lane':
                    self.lane = put(self.lane, k, pol)
                elif src == 'pattern' and pol:
                    self.pins = self.pins & ~(e.x >> 8) | e.x & 255
        return [self.pins, flags, self.lane, ready, r.getrandbits(32), r.random() < self.push, r.random() < self.pop]


class ScriptLane:
    """A lane that answers from the script and notes what the program does to it."""
    _cmds = ()

    def __init__(self, play, k):
        self.play, self.k = play, k
        for name in ('push_tx', 'take_rx', 'crc_emit', 'crc_reset', 'write_mode', 'write_line', 'rx_arm'):
            setattr(self, name, lambda *a, name=name: play.note('lane', k, name, *a))

    tx_room = rx_count = property(lambda self: 32 if self.play.now[3] else 0)
    rx_data = property(lambda self: self.play.now[4])

    def status(self):
        return self.play.now[2]

    def crc_read(self):
        return self.play.now[4]

    def crc_emit_ready(self):
        return self.play.now[3]

    def present(self, *a):
        pass
    step = write_cfg = present


class Play:
    """One run of a program on the golden model, one tick in each slot, seen with the eyes of a certificate.

    time     what the pads and the FIFOs see: [(tick, what)] of edges, takes, gives and stalls
    others   what has no table: [(tick, what)] of flags, lane commands, interrupts and stored words
    data     levels, words and values: [(tick, ...)]
    pairs    {(table, to, from): {(first tick, last tick)}} as measured
    wrong    what the certificate does not allow, or None
    """

    def __init__(self, cert, script, ticks, guide=None, watch=(), states=False, memory=None):
        self.cert, self.cfg = cert, cert['config']
        self.time, self.others, self.data, self.pairs, self.seen = [], [], [], {}, {}
        self.wrong, self.issued, self.looked, self.flags, self.way = None, Counter(), [], [], []
        self.edges = set(cert['times']['since_wait'])
        self.at = {}
        for s in cert['states']:
            self.at.setdefault(s[0], []).append(s)
        self.unknown = {a: {s[2] != M16 or bool(self.isn(a)['tmo_en'] and s[16] != M16) for s in self.at[a]}
                        for a in self.at if self.isn(a)['name'] == 'wait' and isa.WAIT_SRCS[self.isn(a)['src']] == 'ticks'}
        self.guard = set(self.at) | set(cert['constants'])
        self.watch, self.states = set(watch), states
        self.last, self.takes, self.gives, self.before = ('start', 0), [], [], None
        m = self.m = golden.Model()
        m.load(script.memory)
        m.load(cert['words'], cert['base'])
        e = self.e = m.engines[0]
        e.cfg.update(**dict(self.cfg, div=256))
        m.start_before(0)
        m.lanes = [ScriptLane(self, 0), ScriptLane(self, 1)]
        write = m.engine_flag_write
        m.engine_flag_write = lambda s, c: (self.note('flag', s, c), write(s, c))
        self.t, sent = 0, 0
        m.step()
        for t in range(ticks):
            self.t = t
            if guide:
                script.ticks.append(guide.choose(e, m))
            elif t >= len(script.ticks):
                break
            self.now = now = script.ticks[t]
            m.pad_in[0] = now[0]
            f = now[1]
            if isinstance(f, int):
                f = f & ~m.flags, ~f & 255
            if f[0] | f[1]:
                m.host_flag_write(*f)
            if now[5] and m.host_push(0, script.words(sent)):
                sent += 1
            if now[6]:
                m.host_pop(0)
            m.step()
            m.step()
            m.step()
            self.flags.append(m.flags)
            if e.delay_left:
                m.step()
                continue
            if not self.tick(e, m):
                break
        self.end = self.t + 1

    def isn(self, a):
        return decode(self.cert['words'][a - self.cert['base']])

    def note(self, what, *more):
        self.others.append((self.t, what))
        self.data.append((self.t, what) + more)

    def levels(self, out, oe):
        if (out, oe) not in self.seen:
            self.seen[out, oe] = [timing.level(q, [0] * 18 + [out, 255, oe, 255]) for q in self.cert['pads']]
        return self.seen[out, oe]

    def pair(self, table, to, since, must=True):
        """Notes a time and compares it with the certificate. Without `must` it may also not be there."""
        src, c = since
        t = self.t
        row = self.cert['times'][table].get(str(to), {}).get(str(src))
        ok = row is not None and row[0] <= t - c and (len(row) == 1 or row[1] is None or t - c <= row[1])
        if ok and table in self.cert['times']['clocks']:
            lo, hi = self.cert['times']['clocks'][table][str(to)][str(src)]
            q = max(self.cfg['div'], 256)
            n = 4 * (t * q // 256) - 4 * (c * q // 256)
            ok = lo <= n and (hi is None or n <= hi)
        if ok or must:
            self.pairs.setdefault((table, str(to), str(src)), set()).add((c, t))
        if must and not ok:
            self.fail('%s: %s since %s takes %d ticks, the certificate says %s' % (table, to, src, t - c, row))
        return ok or must

    def fail(self, text):
        self.wrong = self.wrong or 'tick %d: %s' % (self.t, text)

    def waiting(self, a, d, e):
        """'outside' or 'inside' for an instruction that is a wait this time, None if it is not one."""
        n = d['name']
        if n in ('pull', 'push'):
            return 'outside' if d['block'] else None
        if n == 'wait':
            if isa.WAIT_SRCS[d['src']] != 'ticks':
                return 'outside'
            return 'inside' if True in self.unknown.get(a, ()) else None
        if n == 'out' and (isa.OUT_DSTS[d['dst']] == 'lane' or self.cfg['autopull'] and not e.osr_bits):
            return 'outside'
        if n == 'in' and (isa.IN_SRCS[d['src']] == 'lane' or self.pushes(d, e)):
            return 'outside'
        return 'outside' if n == 'lane' and isa.LANE_SUBS[d['sub']] == 'crc emit' else None

    def pushes(self, d, e):
        return self.cfg['autopush'] and min(32, e.isr_bits + (d['n'] or 32)) >= self.cfg['push_bits']

    def fits(self, a, e, m):
        """Whether the certificate has a state for the engine as it is."""
        regs = ((1, e.x), (3, e.y), (5, e.osr), (8, e.isr), (15, e.tmo), (18, e.out), (20, e.oe))
        ones = ((11, e.z), (12, e.c), (13, e.t), (17, e.lsel))
        cells = [m.mem[b] for b in self.cert['cells']]
        for s in self.at.get(a, ()):
            if (all(not (v ^ s[i]) & s[i + 1] for i, v in regs) and all(s[i] in (2, v) for i, v in ones)
                    and s[7] in (-1, e.osr_bits) and s[10] in (-1, e.isr_bits) and s[14] == e.stack
                    and all(not (w ^ s[22][2 * i]) & s[22][2 * i + 1] for i, w in enumerate(cells))):
                return True
        return False

    def tick(self, e, m):
        """The tick of an instruction. False if the run has to end."""
        t, a, out, oe = self.t, e.pc, e.out, e.oe
        d = decode(m.fetched[0])
        first = not e.stalled
        if d['illegal']:
            m.step()
            self.time.append((t, 'stops'))
            return False
        n = d['name']
        kind = self.waiting(a, d, e)
        if kind == 'inside' and False in self.unknown[a]:
            kind = 'mixed'
        cond = isa.CONDS[d['cond']].strip('!') if n in ('jmp', 'call', 'ret') else None
        take = n == 'pull' or n == 'out' and self.cfg['autopull'] and not e.osr_bits
        give = n == 'push' or n == 'in' and self.pushes(d, e)
        poll = str(a) in self.cert['polls']
        if first:
            self.issued[a] += 1
            self.way.append(a)
            again = self.before == a and n == 'jmp' and d['addr'] == a      # a counted loop is one step there
            self.before = a
            if self.states and not again and not self.fits(a, e, m):
                self.fail('the certificate has no state for the engine at address %d' % a)
            if (kind or poll or n in ('pull', 'push') or cond in ('txe', 'rxf')) and self.last and kind != 'mixed':
                if self.last[0] != str(a) or not again:
                    self.pair('arrive', a, self.last)
            self.asks(a, take or cond == 'txe', give or cond == 'rxf')
        if a in self.watch:
            self.looked.append((t, first, e.x))
        irqs = len(m.irqs)
        m.step()
        done = m.trace['retire']
        # Side-set first, then the end of the wait, then the instruction's own pins.
        mid = out
        if d['ss_en']:
            for i in range(self.cfg['side_count']):
                b = 1 << (self.cfg['side_base'] + i & 7)
                mid = mid | b if d['ss'] >> i & 1 else mid & ~b
        before = self.levels(out, oe)
        side = before if mid == out else self.levels(mid, oe)
        after = side if (e.out, e.oe) == (mid, oe) else self.levels(e.out, e.oe)
        if first:
            self.edge(a, 's', before, side)
        if kind == 'outside' and first and not done:
            self.time.append((t, 'waits'))
        if done:
            if kind == 'outside' and not first:
                self.time.append((t, 'goes on'))
            if kind or poll:
                late = n == 'wait' and d['tmo_en'] and e.t
                self.last = None if kind == 'mixed' else ('%d!' % a if late else str(a), t)
            if take or give:
                self.time.append((t, 'takes a word' if take else 'gives a word'))
                (self.takes if take else self.gives).append((a, t))
                if give and e.rx:
                    self.data.append((t, 'gives', e.rx[-1], len(e.rx), e.rx_overflow))
            self.edge(a, 'o', side, after)
        for p, x, y in zip(self.cert['pads'], before, after):
            if x != y:
                self.data.append((t, p['pad'], y))
        if len(m.irqs) > irqs:
            self.note('interrupt', m.irqs[-1][2])
        if e.status != golden.RUNNING:
            self.time.append((t, 'stops'))
            return False
        if e.mem_req and e.mem_req[0] == 'st':
            hit = e.mem_req[1]
            self.note('memory', hit, e.mem_req[2])
            if hit in self.guard or hit in self.cert['cells'] and a in self.cert['loose_stores']:
                return False                # a store that the certificate assumes away
        return True

    def edge(self, a, part, before, after):
        """A write to the pads. One that changes nothing and has no time in the certificate is no edge."""
        key = '%d%s' % (a, part)
        if key in self.edges:
            if self.last is None:
                self.time.append((self.t, 'writes the pads'))
            elif self.pair('since_wait', key, self.last, before != after):
                self.time.append((self.t, 'writes the pads'))
        elif before != after:
            self.fail('address %d moves a pad, and the certificate has no edge %s' % (a, key))

    def asks(self, a, ask, check):
        """The tables for the host: each ends at the first ask behind the last take."""
        for on, done, one, two in ((ask, self.takes, 'take1', 'take2'), (check, self.gives, None, 'give2')):
            if not on:
                continue
            fresh = done and done[-1] is not None
            if fresh:
                if one:
                    self.pair(one, a, done[-1])
                if len(done) > 2 and done[-3] is not None:
                    self.pair(two, a, done[-3])
                elif len(done) == 2:
                    self.pair(two, a, done[0])
                done.append(None)


# ------------------------------------------------------------------ what a run says about a change

def mirror(script, run, d):
    """The same script with the other level where the changed instruction looks. None if that cannot be."""
    s = script.copy()
    n = len(run.flags)
    what = isa.CONDS[d['cond']].strip('!') if 'cond' in d else isa.WAIT_SRCS[d['src']]
    k = d['idx'] if 'idx' in d else d['arg'] & 7
    if what == 'flag':
        for t in range(n):
            s.ticks[t][1] = run.flags[t]
    turned = set()
    for t, first, x in run.looked:
        if what == 'pin':
            s.ticks[t][0] ^= 1 << k
        elif what == 'edge':
            turned |= {t, t - 1} if first and t else {t}
        elif what == 'lane':
            s.ticks[t][2] ^= 1 << k
        elif what == 'flag':
            s.ticks[t][1] ^= 1 << k
        elif what == 'pattern':
            mask, pins = x >> 8, s.ticks[t][0]
            if not mask or x & 255 & ~mask:
                return None
            s.ticks[t][0] = pins ^ mask & -mask if pins & mask == x & 255 else pins & ~mask | x & 255
        else:
            return None
    for t in turned:
        s.ticks[t][0] ^= 1 << k
    return s


def first_change(a, b, end, clock):
    """The first place where two lists of events differ, in words, or None."""
    a, b = [(clock[0](e[0]),) + e[1:] for e in a if e[0] < end], [(clock[1](e[0]),) + e[1:] for e in b if e[0] < end]
    if a == b:
        return None
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    say = lambda q: 'clock %d: %s' % (q[i][0], ' '.join(map(str, q[i][1:]))) if i < len(q) else 'nothing more'
    return 'old %s, new %s' % (say(a), say(b))


def truth(p, fault, old, new, names):
    """Runs the old and the new program in the same worlds. Returns what differs."""
    targets = [int(a) for a in fault['new']] or [p.config['entry']]
    if not {s[0] for s in old['states'] + new['states']} & set(targets):
        return None
    div = [max(c['config']['div'], 256) for c in (old, new)]
    clock = [lambda t, q=q: 4 * (t * q // 256) for q in div]
    res = {'runs': 0, 'ticks': 0, 'reached': 0, 'wrong': None, 'time': None, 'others': None, 'data': None, 'place': None, 'way': None}
    worlds = [(i, TICKS) for i in range(2 * RUNS)] + [(i, LONG_TICKS) for i in range(2 * RUNS, 2 * RUNS + 2)]
    turned = []
    for i, ticks in worlds:
        if i >= 2 * RUNS and res['reached']:
            break
        seed = '%s run %s %s %d' % (SEED, p.key, fault['draw'], i)
        script = Script(seed, p)
        lead = new if i % 2 else old
        guide = Guide(seed, lead, targets)
        made = Play(lead, script, ticks, guide, targets)
        also = Play(old if i % 2 else new, script, ticks, None, targets)
        a, b = (also, made) if i % 2 else (made, also)
        end = min(a.end, b.end)
        res['runs'] += 2
        res['ticks'] += a.end + b.end
        res['reached'] += sum(a.issued[q] + b.issued[q] for q in targets)
        for name, run in (('old', a), ('new', b)):
            if run.wrong and not res['wrong']:
                res['wrong'] = '%s program, run %d, %s' % (name, i, run.wrong)
        for what, x, y in (('time', a.time, b.time), ('others', a.others, b.others), ('data', a.data, b.data)):
            # A store that ends one run ends the comparison. An engine that stops does not.
            stop = end if a.time[-1:] != [(a.end - 1, 'stops')] and b.time[-1:] != [(b.end - 1, 'stops')] else max(a.end, b.end)
            res[what] = res[what] or first_change(x, y, stop, clock)
        if res['way'] is None:
            x, y = a.way, [names.get(q, q) for q in b.way]
            k = next((k for k, (u, v) in enumerate(zip(x, y)) if u != v), None)
            if k is not None and not names:
                res['way'] = 'after address %d the old program goes to %d and the new one to %d' % (x[k - 1], x[k], y[k])
            elif k is not None:
                res['way'] = 'the instructions are executed in another order from number %d on' % (k + 1)
        known = lambda s: re.sub(r'\d+', lambda q: str(names.get(int(q.group()), int(q.group()))), s)
        took = [{(k[0], k[1], k[2]): {c(t) - c(s) for s, t in v} for k, v in run.pairs.items()} for run, c in zip((a, b), clock)]
        took[1] = {(k[0], known(k[1]), known(k[2])): v for k, v in took[1].items()}
        for k in sorted(took[0].keys() & took[1].keys()):
            if k[0] in ('since_wait', 'arrive') and took[0][k] != took[1][k]:
                if res['place'] is None or (k[0] == 'since_wait') > (res['place'][0] == 'since_wait'):
                    res['place'] = list(k) + [sorted(took[0][k] - took[1][k])[:6], sorted(took[1][k] - took[0][k])[:6],
                                                old['times']['clocks'][k[0]].get(k[1], {}).get(k[2])]
        if fault['kind'] in ('condition turned round', 'level of WAIT turned round') and not i % 2:
            s = mirror(script, a, decode(p.words[targets[0] - p.base]))
            if s:
                c = Play(new, s, ticks)
                value = lambda run: [q for q in run.data if q[1] != 'flag']      # a flag that is consumed gets the other level too
                turned.append(a.looked and not any(first_change(x, y, max(a.end, c.end), clock) for x, y in
                                                  ((a.time, c.time), (a.others, c.others), (value(a), value(c)))))
    res['mirror'] = [sum(map(bool, turned)), len(turned)]
    return res


def explain(p, fault, r, extra, accepted):
    """(category, sentence) for a changed program that the explorer's tables do not show."""
    where = place(p, fault)
    if r is None:
        return 'never executed', '%s is in no state of the old and of the new certificate.' % where
    runs = '%d runs with %d ticks' % (r['runs'], r['ticks'])
    if r['wrong']:
        return 'MISSED', '%s: the model does what the tables do not allow: %s.' % (where, r['wrong'])
    if not r['reached']:
        return 'not reached', '%s was not executed in %s. %s' % (where, runs, 'The checker accepts the old certificate for the new '
                                                                 'program, so its times hold for both.' if accepted else 'This stays open.')
    if r['time'] is None and r['others'] is None:
        if r['data'] is None:
            return 'equivalent', '%s: %s show no difference. The change was executed %d times.' % (where, runs, r['reached'])
        return 'only data changes', '%s: in %s everything comes at the same clock. What differs is a value: %s.' % (where, runs, r['data'])
    if r['time'] is None:
        return 'no table for it', ('%s: no edge, no word and no stall moves in %s. A flag, a lane command, an interrupt or a stored '
                                   'word does, and the four tables do not speak of them: %s.%s' % (where, runs, r['others'], also(extra)))
    if r['mirror'][1] and r['mirror'][0] == r['mirror'][1]:
        return 'waits for the other level', ('%s: with the other level at the moments when this instruction looks, the new program '
                                             'does the same as the old one at every clock, in %d of %d runs. The tables take the level as free, '
                                             'so their times are the same. With equal levels: %s.' % (where, *r['mirror'], r['time']))
    if extra:
        return 'in another table', '%s: a time changes (%s). The four tables are the same.%s' % (where, r['time'], also(extra))
    if r['place']:
        table, to, since, a, b, row = r['place']
        only = ' and '.join('%s clocks only in the %s program' % (', '.join(map(str, v)), name) for v, name in ((a, 'old'), (b, 'new')) if v)
        return 'inside a range', ('%s: in the same world, %s %s from %s takes %s. The tool gives the range %s clocks for both programs, and every '
                                  'measured time is in it.' % (where, table, to, since, only, row))
    return 'other order of the same times', ('%s: every time between a wait and an edge or the next wait that both runs show is the same. %s The first '
                                             'difference: %s.' % (where, 'The way through the program is not: %s.' % r['way'] if r['way'] else
                                                                  'So is the way through the program, but its waits end at other clocks.', r['time']))


def also(extra):
    return ' The certificate shows it in %s (%s).' % (', '.join(extra), next(iter(extra.values()))[1]) if extra else ''


def place(p, fault):
    if fault['kind'] == DIV_KIND:
        return '%s: DIV %d becomes %d' % (p.key, p.config['div'], p.config['div'] + 1)
    text = lambda w: isa.disasm(w, p.config['side_count'])
    a = fault['address']
    old, new = p.words[a - p.base], fault['new'][str(a)]
    if fault['kind'] == SWAP_KIND:
        return '%s line %d, address %d: %r exchanged with %r behind it' % (p.key, p.lines[a], a, text(old), text(new))
    return '%s line %d, address %d: %r becomes %r' % (p.key, p.lines[a], a, text(old), text(new))


def refuses(cert):
    """The checker's reason, or None if it accepts."""
    try:
        checker.check(cert)
    except checker.Reject as e:
        return str(e)
    return None


def holds(p, cert, draw, targets=()):
    """Runs the program of a certificate and asks for a state and a time in it at every step.
    Returns (instructions looked at, what does not fit or None)."""
    count = 0
    for i in range(RUNS):
        seed = '%s holds %s %s %d' % (SEED, p.key, draw, i)
        run = Play(cert, Script(seed, p), TICKS, Guide(seed, cert, list(targets) or [cert['config']['entry']]), states=True)
        count += sum(run.issued.values())
        if run.wrong:
            return count, run.wrong
    return count, None


def why_accepted(p, fault, old, mixed):
    """(category, sentence) for an old certificate that the checker accepts with the new program in it."""
    where = place(p, fault)
    count, wrong = holds(p, mixed, fault['draw'], map(int, fault['new']))
    if wrong:
        return 'MISSED', '%s: the checker accepts, but the model leaves the certificate: %s.' % (where, wrong)
    fact = 'On the model, all %d instructions that were executed fit a state and a time of it.' % count
    if fault['kind'] == DIV_KIND:
        return 'same clocks', '%s: every time of this certificate, rounded to whole slots, is the same with both. %s' % (where, fact)
    targets = {int(a) for a in fault['new']}
    at = [s for s in old['states'] if s[0] in targets]
    if not at:
        return 'never executed', '%s is in no state of the certificate. %s' % (where, fact)
    return 'still true', ('%s: %s The certificate also holds for the new program. %s' % (where, same_steps(old, mixed, at), fact))


def same_steps(old, mixed, at):
    """Compares what the checker's own step function makes of the states at the changed addresses."""
    a, b = (checker.Program(c, checker.check_states(c)) for c in (old, mixed))
    same = 0
    for s in at:
        s = s[:14] + [tuple(s[14])] + s[15:22] + s[22]
        x, y = ({(tuple(o) if o else None, k) for o, k in q.run[s[0]](list(s))} for q in (a, b))
        same += x == y
    if same == len(at):
        return ('from each of the %d states with this address, the old and the new instruction lead to the same states in the same time.' % same)
    return ('in %d of %d states with this address the two instructions lead to the same states in the same time. In the others, the '
            'next states in the certificate cover what both do.' % (same, len(at)))


def run_program(p, old, fault):
    """One changed program: the checker, the explorer, and the model for what they do not notice."""
    res = dict(fault)
    words, cfg = changed(p, fault)
    if fault['address'] is not None:
        res['line'] = p.lines[fault['address']]
    res['change'] = place(p, fault)
    mixed = dict(old, words=words, config=cfg)
    reason = refuses(mixed)
    res['checker'] = {'noticed': reason is not None, 'reason': reason}
    if reason is None:
        res['checker']['category'], res['checker']['why'] = why_accepted(p, fault, old, mixed)
    names = {}
    if fault['kind'] == SWAP_KIND:
        a = fault['address']
        names = {a: a + 1, a + 1: a}
    try:
        new = p.explore(words, cfg)
    except explorer.Open as e:
        res['tool'] = {'noticed': True, 'open': str(e)}
        return res
    refused = refuses(new)
    tm = p.timing(old), p.timing(new)
    diff = differences(say(tm[0], {}), say(tm[1], names))
    res['tool'] = {'noticed': bool(diff), 'tables': diff}
    if refused is not None:
        res['tool']['bug'] = 'the checker refuses the new certificate: ' + refused
    if reason is None and fault['kind'] != DIV_KIND and within(new, old) is False:
        res['checker']['bug'] = 'the checker accepts the old certificate, but the explorer finds times outside of it'
    if not diff:
        extra = differences(more(tm[0], {}), more(tm[1], names))
        r = truth(p, fault, old, new, names)
        res['tool']['model'] = r
        res['tool']['category'], res['tool']['why'] = explain(p, fault, r, extra, reason is None)
        res['tool']['time_changes'] = r is not None and r['time'] is not None
    return res


# ------------------------------------------------------------------ changed certificates

WIDE = {1: 16, 3: 16, 5: 32, 8: 32, 15: 16, 18: 8, 20: 8}       # places of the values in a state, and their widths
READS = {'out_right': 'instructions that fill or empty the OSR', 'in_right': 'an IN', 'pull_bits': 'a pull', 'push_bits': 'an automatic push',
         'autopull': 'an OUT', 'autopush': 'an IN', 'side_base': 'a side-set', 'side_count': 'a side-set', 'out_base': 'an OUT to pins',
         'in_base': 'an instruction that reads the pins in this order', 'wrap_bottom': 'the wrap', 'wrap_top': 'the wrap', 'entry': 'the start',
         'div': 'every time in clocks'}


def reads(cert, field):
    """Addresses of the executed instructions that a setting means something to."""
    res, cfg = set(), cert['config']
    for a in sorted({s[0] for s in cert['states']}):
        d = decode(cert['words'][a - cert['base']])
        n = d['name']
        auto = n == 'out' and cfg['autopull']
        if (field == 'out_right' and n in ('out', 'pull') or field == 'in_right' and n == 'in' or field == 'pull_bits' and (n == 'pull' or auto)
                or field == 'push_bits' and n == 'in' and cfg['autopush'] or field == 'autopull' and n == 'out' or field == 'autopush' and n == 'in'
                or field in ('side_base', 'side_count') and d['ss_en'] or field == 'out_base' and n == 'out' and d['dst'] < 2
                or field == 'in_base' and (n == 'in' and d['src'] == 0 or n == 'st' and isa.ST_REGS[d['reg']] == 'pins')
                or field == 'wrap_top' and a == cfg['wrap_top'] or field == 'wrap_bottom' and a == cfg['wrap_top']
                or field in ('entry', 'div')):
            res.add(a)
    return sorted(res)


def rows(times, clocks=False):
    """[(table, its name, key, key)] of all entries."""
    t = times['clocks'] if clocks else times
    return [(name, to, src) for name in TABLES if name in t for to in sorted(t[name]) for src in sorted(t[name][to])]


def bits(cert, known, only=None):
    """[(state, place, bit)] of the known or the unknown bits. Counts and flags are places with bit None."""
    res = []
    for i, s in enumerate(cert['states'] if only is None else cert['states'][:only]):
        for q, width in WIDE.items():
            res += [(i, q, b) for b in range(width) if (s[q + 1] >> b & 1) == known]
        res += [(i, q, None) for q in (7, 10) if (s[q] >= 0) == known] + [(i, q, None) for q in (11, 12, 13) if (s[q] < 2) == known]
    return res


def turn(s, q, b, known, rng):
    """Changes one bit, flag or count of a state. Returns what was done, in words."""
    name = {1: 'X', 3: 'Y', 5: 'OSR', 7: 'osr_bits', 8: 'ISR', 10: 'isr_bits', 11: 'Z', 12: 'C', 13: 'T', 15: 'TMO', 18: 'out', 20: 'oe'}[q]
    was = s[q]
    if b is None:
        s[q] = rng.choice([v for v in (range(33) if q in (7, 10) else (0, 1)) if v != was])
        return '%s from %s to %d' % (name, was if known else 'unknown', s[q])
    if known:
        s[q] ^= 1 << b
        return 'bit %d of %s from %d to %d' % (b, name, was >> b & 1, s[q] >> b & 1)
    s[q + 1] |= 1 << b
    s[q] |= rng.randrange(2) << b
    return 'bit %d of %s from unknown to %d' % (b, name, s[q] >> b & 1)


CERT_KINDS = ('time changed by 1 tick', 'time changed by 4 clocks', 'entry removed', 'entry added', 'deadline raised', 'state removed',
              'known bit turned round', 'unknown bit called known', 'next state removed', 'next state replaced', 'poll removed',
              'period of a poll changed', 'constant removed', 'loose store removed', 'start state changed', 'setting changed', 'pad changed')
SURE = CERT_KINDS[:5] + ('poll removed', 'period of a poll changed')      # a certificate with this change cannot be true


def fitting(cert):
    """The kinds that fit a certificate."""
    t = cert['times']
    no = set()
    if not rows(t):
        no |= {'time changed by 1 tick', 'entry removed', 'entry added'}
    if not rows(t, True):
        no.add('time changed by 4 clocks')
    if not any(t[k] for k in ('take1', 'take2', 'give2')):
        no.add('deadline raised')
    if len(cert['states']) < 2:
        no |= {'state removed', 'next state replaced'}
    for key, kinds in (('polls', ('poll removed', 'period of a poll changed')), ('constants', ('constant removed',)),
                       ('loose_stores', ('loose store removed',)), ('pads', ('pad changed',))):
        if not cert[key]:
            no |= set(kinds)
    return [k for k in CERT_KINDS if k not in no]


def damage(cert, kind, rng):
    """(changed certificate, what was changed in words)"""
    c = dict(cert)
    for key in ('times', 'states', 'next', 'polls', 'constants', 'loose_stores', 'config', 'pads'):
        c[key] = copy.deepcopy(cert[key])
    t = c['times']
    if kind in ('time changed by 1 tick', 'time changed by 4 clocks', 'entry removed', 'deadline raised'):
        in_clocks = kind == 'time changed by 4 clocks' or kind == 'entry removed' and rng.random() < 0.3 and bool(rows(t, True))
        part = t['clocks'] if in_clocks else t
        name, to, src = rng.choice([r for r in rows(t, in_clocks) if kind != 'deadline raised' or r[0] in ('take1', 'take2', 'give2')])
        row = part[name][to][src]
        where = '%s%s, %s from %s' % ('clocks ' if in_clocks else '', name, to, src)
        if kind == 'entry removed':
            del part[name][to][src]
            if not part[name][to]:
                del part[name][to]
            return c, '%s, %s removed' % (where, row)
        was = list(row)
        i = rng.choice([i for i, v in enumerate(row) if v is not None])
        step = rng.randint(1, 8) if kind == 'deadline raised' else rng.choice((-1, 1)) * (4 if in_clocks else 1)
        row[i] += step
        return c, '%s: %s becomes %s' % (where, was, row)
    if kind == 'entry added':
        name = rng.choice([n for n in TABLES if t[n]])
        keys = sorted({s for row in t[name].values() for s in row} | {str(s[0]) for s in c['states']})
        name_to = sorted(t[name])
        to, src = rng.choice([(a, b) for a in name_to for b in keys if b not in t[name][a]] or [('1023', 'start')])
        row = list(rng.choice([r for q in t[name].values() for r in q.values()]))
        t[name].setdefault(to, {})[src] = row
        if name in t['clocks']:
            q = max(c['config']['div'], 256)
            t['clocks'][name].setdefault(to, {})[src] = [4 * (row[0] * q // 256), None if row[1] is None else 4 * -(-row[1] * q // 256)]
        return c, '%s, %s from %s: %s added' % (name, to, src, row)
    if kind == 'state removed':
        i = rng.randrange(1, len(c['states']))
        pc = c['states'].pop(i)[0]
        c['next'].pop(i)
        c['next'] = [[j - (j > i) for j in row if j != i] for row in c['next']]
        return c, 'state %d at address %d removed, with every mention of it' % (i, pc)
    if kind in ('known bit turned round', 'unknown bit called known', 'start state changed'):
        known = kind != 'unknown bit called known'
        i, q, b = rng.choice(bits(c, known, 1 if kind == 'start state changed' else None) or [(0, 1, 0)])
        text = turn(c['states'][i], q, b, known, rng)
        return c, 'state %d at address %d: %s' % (i, c['states'][i][0], text)
    if kind in ('next state removed', 'next state replaced'):
        i = rng.choice([i for i, row in enumerate(c['next']) if row])
        k = rng.randrange(len(c['next'][i]))
        was = c['next'][i][k]
        if kind == 'next state removed':
            del c['next'][i][k]
            return c, 'state %d at address %d: %d removed from its next states' % (i, c['states'][i][0], was)
        c['next'][i][k] = rng.choice([j for j in range(len(c['states'])) if j not in c['next'][i]] or [was ^ 1])
        return c, 'state %d at address %d: next state %d replaced by %d' % (i, c['states'][i][0], was, c['next'][i][k])
    if kind in ('poll removed', 'period of a poll changed'):
        a = rng.choice(sorted(c['polls']))
        was = list(c['polls'][a])
        if kind == 'poll removed':
            del c['polls'][a]
            return c, 'poll %s, %s removed' % (a, was)
        c['polls'][a][1] = 1 if was[1] is None else was[1] + rng.choice((-1, 1))
        return c, 'poll %s: %s becomes %s' % (a, was, c['polls'][a])
    if kind in ('constant removed', 'loose store removed'):
        key = 'constants' if kind == 'constant removed' else 'loose_stores'
        a = c[key].pop(rng.randrange(len(c[key])))
        return c, 'address %d removed from %s' % (a, key)
    if kind == 'setting changed':
        key = rng.choice(sorted(c['config']))
        was = c['config'][key]
        if key == 'div' or key in ('entry', 'wrap_bottom', 'wrap_top'):
            c['config'][key] = was + 1 if was < 1023 or key == 'div' else was - 1
        else:
            c['config'][key] = rng.choice([v for v in checker.CONFIG[key] if v != was])
        c['field'] = key
        return c, '%s from %d to %d' % (key, was, c['config'][key])
    p = rng.choice(c['pads'])
    key = rng.choice(('src', 'oe', 'od'))
    was = p[key]
    p[key] = not was if key == 'od' else rng.choice([v for v in (None, *range(8)) if v != was])
    c['field'] = 'pad'
    return c, 'pad %s: %s from %s to %s' % (p['pad'], key, was, p[key])


def within(new, old):
    """Whether the times of one certificate lie in the ranges of another, or None if their waits are not the same."""
    if new['polls'].keys() != old['polls'].keys():
        return None
    for name in ('since_wait', 'arrive', 'take1', 'take2', 'give2'):
        for to, row in new['times'][name].items():
            for src, t in row.items():
                u = old['times'][name].get(to, {}).get(src)
                if u is None or t[0] < u[0] or len(t) > 1 and u[1] is not None and (t[1] is None or t[1] > u[1]):
                    return False
    return True


def run_certificate(p, old, fault):
    """One changed certificate: the checker, and the model for one that it accepts."""
    rng = random.Random('%s certificate %d change' % (SEED, fault['draw']))
    kind = rng.choice(fitting(old))
    c, text = damage(old, kind, rng)
    field = c.pop('field', None)
    res = dict(fault, kind=kind, change='%s: %s' % (p.key, text))
    reason = refuses(c)
    res['noticed'], res['reason'] = reason is not None, reason
    if reason is not None:
        return res
    count, wrong = holds(p, c, 'certificate %d' % fault['draw'])
    if wrong or kind in SURE:
        res['category'] = 'MISSED'
        res['why'] = '%s. The checker accepts it, and %s.' % (res['change'], wrong or 'the tables can only have one value')
        return res
    fact = 'On the model, all %d instructions that were executed fit a state and a time of it.' % count
    res['category'] = 'still true'
    if field:
        new = p.explore(pads=c['pads'], config=c['config'])
        same = not differences(say(p.timing(c), {}), say(p.timing(new), {}))
        if not same and not within(new, c):
            res['category'] = 'MISSED'
        says = ('the same tables' if same else 'times inside of these ranges, so the certificate is true but less exact'
                if within(new, c) else 'other tables')
        if field == 'pad':
            use = 'The edges of this certificate do not depend on it.'
        else:
            used = reads(old, field)
            use = 'It matters to %s, and the program executes %s.' % (READS[field], 'none' if not used else 'that at %s' % ', '.join(map(str, used[:4])))
        res['why'] = '%s. %s Explored with the change, the program has %s. %s' % (res['change'], use, says, fact)
    elif kind in ('constant removed', 'loose store removed'):
        res['why'] = '%s. The certificate then assumes less, and its states and times need no more than that. %s' % (res['change'], fact)
    else:
        res['why'] = '%s. The list still covers every state that follows from another, so it is another true list with the same times. %s' % (
            res['change'], fact)
    return res


def plan_certificates(pool, count):
    keys, plan = sorted(pool), []
    for n in range(count):
        plan.append({'draw': n, 'program': random.Random('%s certificate %d' % (SEED, n)).choice(keys)})
    return plan


# ------------------------------------------------------------------ all of them

def work(job):
    """All faults of one program."""
    p, programs, certs = job
    t = time.time()
    old = p.explore()
    reason = refuses(old)
    if reason is not None:
        raise SystemExit('%s: the checker refuses the certificate without a fault: %s' % (p.key, reason))
    return p.key, [run_program(p, old, f) for f in programs], [run_certificate(p, old, f) for f in certs], round(time.time() - t, 1)


def bugs(programs, certs):
    """Everything that no explanation covers, in words."""
    res = []
    for r in programs:
        for part in ('tool', 'checker'):
            q = r[part]
            if q.get('bug'):
                res.append('%s: %s' % (r['change'], q['bug']))
            if q.get('category') == 'MISSED':
                res.append('%s: %s' % (part, q['why']))
    return res + ['certificate: ' + r['why'] for r in certs if r.get('category') == 'MISSED']


def summary(programs, certs):
    count = lambda seq: dict(sorted(Counter(seq).items()))
    return {
        'programs': len(programs), 'tool_noticed': sum(r['tool']['noticed'] for r in programs),
        'tool_refused': sum('open' in r['tool'] for r in programs),
        'tool_missed': count(r['tool']['category'] for r in programs if not r['tool']['noticed']),
        'tool_missed_and_a_time_changes': sum(bool(r['tool'].get('time_changes')) for r in programs),
        'checker_noticed': sum(r['checker']['noticed'] for r in programs),
        'checker_accepted': count(r['checker']['category'] for r in programs if not r['checker']['noticed']),
        'kinds': {k: [len(q), sum(r['tool']['noticed'] for r in q), sum(r['checker']['noticed'] for r in q)]
                  for k in KINDS for q in [[r for r in programs if r['kind'] == k]] if q},
        'certificates': len(certs), 'certificates_noticed': sum(r['noticed'] for r in certs),
        'certificates_accepted': count(r['category'] for r in certs if not r['noticed']),
        'certificate_kinds': {k: [len(q), sum(r['noticed'] for r in q)] for k in CERT_KINDS for q in [[r for r in certs if r['kind'] == k]] if q},
        'open': [r['tool']['why'] for r in programs if r['tool'].get('category') == 'not reached' and r['checker']['noticed']],
        'bugs': bugs(programs, certs)}


def run(pool, programs, certs, jobs):
    keys = sorted({f['program'] for f in programs + certs})
    todo = [(pool[k], [f for f in programs if f['program'] == k], [f for f in certs if f['program'] == k]) for k in keys]
    done, a, b = 0, [], []
    with multiprocessing.Pool(jobs) as q:
        for key, x, y, seconds in q.imap_unordered(work, todo):
            a += x
            b += y
            done += 1
            print('%d of %d programs, %s: %d faults, %.1f s' % (done, len(todo), key, len(x) + len(y), seconds), flush=True)
    return sorted(a, key=lambda r: r['draw']), sorted(b, key=lambda r: r['draw'])


def short(pool, jobs):
    """Runs the first recorded faults of small programs again and compares them with faults.json."""
    kept, known = library.read('faults.json'), library.read('library.json')
    small = {k for k in pool if known[k]['states'] <= SHORT['states']}
    parts = [[r for r in kept[k] if r['program'] in small][:SHORT[k]] for k in ('programs', 'certificates')]
    plan = [[{k: r[k] for k in ('draw', 'program', 'kind', 'address', 'new') if k in r} for r in parts[0]],
            [{k: r[k] for k in ('draw', 'program')} for r in parts[1]]]
    got = run(pool, *plan, jobs)
    bad = [r['change'] for old, new in zip(parts, got) for r, s in zip(old, new) if r != json.loads(json.dumps(s))]
    for text in bad:
        print('not as in faults.json: ' + text)
    return got, bad


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--short', action='store_true')
    ap.add_argument('--try', dest='small', action='store_true', help='only the template and the small programs in this file')
    ap.add_argument('--jobs', type=int, default=2)
    a = ap.parse_args()
    bad = []
    if a.short:
        (programs, certs), bad = short(from_library(), a.jobs)
    else:
        pool = small_programs() if a.small else from_library()
        programs, certs = run(pool, plan_programs(pool, PROGRAMS), plan_certificates(pool, CERTIFICATES), a.jobs)
    s = summary(programs, certs)
    if not a.short and not a.small:
        library.write('faults.json', {'seed': SEED, 'from': sorted(pool), 'most_states': MOST_STATES, 'summary': s,
                                      'programs': programs, 'certificates': certs})
    if a.small:
        for r in programs:
            for part in ('checker', 'tool'):
                if not r[part]['noticed']:
                    print('%s, %s: %s' % (part, r[part]['category'], r[part]['why']))
        for r in certs:
            if not r['noticed']:
                print('certificate, %s: %s' % (r['category'], r['why']))
    print(json.dumps(s, indent=1))
    return 1 if s['bugs'] or bad else 0


if __name__ == '__main__':
    sys.exit(main())
