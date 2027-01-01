"""Runs the scenarios of the predicted deadlines and answer times on the golden model.

Tick t of an engine falls into slot floor(t * DIV / 256) after its first issue, whatever the
program does, so a scenario is a list of what happens before which tick.
"""

import timing
from explorer import isa
from chameleon import model as golden

START = 4                       # clock of the first issue after Model.start_before


def slot(t, div):
    return t * max(div, 256) // 256


def clock(t, div):
    return START + 4 * slot(t, div)


class FreeLane:
    """A lane whose answers the scenario gives. It always has room and always has bits."""

    def __init__(self, run):
        self.run = run
        self._cmds = []
        self.tx_room, self.rx_count = 32, 32

    def status(self):
        return self.run.lane_status

    @property
    def rx_data(self):
        return self.run.asked.get('lane', 0)

    def crc_read(self):
        return self.run.asked.get('crc', 0)

    def crc_emit_ready(self):
        return True

    def present(self, *a):
        pass
    step = push_tx = take_rx = crc_emit = crc_reset = write_mode = write_line = rx_arm = write_cfg = present


class Run:
    """One run. `hold` = (tick, extra): from this tick on everything happens `extra` ticks later,
    because the wait that is issued there is kept waiting."""

    def __init__(self, cert, sc, hold=None, div=None):
        self.cert, self.sc = cert, sc
        self.div = div or cert['config']['div']
        self.hold = hold
        m = self.m = golden.Model()
        m.load(cert['words'], cert['base'])
        for a, w in sc['memory']:
            m.mem[a] = w
        m.engines[0].cfg.update(**dict(cert['config'], div=self.div))
        if sc['start']:
            m.engines[0].cfg.update(entry=sc['start']['pc'])
        m.start_before(0)
        self.lane_status, self.asked = 0, {}
        m.lanes = [FreeLane(self), FreeLane(self)]
        self.events = []        # (clock, order, function)
        self.trace, self.pads = [], []
        self.rx = []

    def at(self, t):
        """The tick of the run for a tick of the scenario."""
        if self.hold and t > self.hold[0]:
            return t + self.hold[1]
        return t

    def when(self, t):
        return clock(self.at(t), self.div)

    def issued(self, t):
        """Clock in which the instruction issued at scenario tick t finishes waiting."""
        if self.hold and t == self.hold[0]:
            return clock(t + self.hold[1], self.div)
        return self.when(t)

    def clock_of(self, t):
        """Clock in which the instruction of scenario tick t is issued, before any hold."""
        return clock(t, self.div)

    def add(self, c, f, order=0):
        self.events.append((max(0, c), order, len(self.events), f))

    def environment(self):
        """Pins, flags and lane answers, each just before the tick that looks at them."""
        m = self.m
        state = {'pins': 0}

        def pins(p):
            def f():
                v = state['pins']
                for k, b in p:
                    v = v | 1 << k if b else v & ~(1 << k)
                state['pins'] = m.pad_in[0] = v
            return f

        def flag(k, want):
            return lambda: (m.flags >> k & 1) != want and m.host_flag_write(1 << k if want else 0, 0 if want else 1 << k)

        def lane(k, want):
            def f():
                self.lane_status = self.lane_status & ~(1 << k) | want << k
            return f
        for t, p in self.sc['pins']:
            self.add(self.issued(t) - 3, pins(p), 1)
        for t, k, want in self.sc['flags']:
            if k != 'evt':
                self.add(self.issued(t) - 1, flag(k, want), 1)
        for t, k, want in self.sc['lanes']:
            self.add(self.issued(t) - 1, lane(k, want), 1)
        for t, src, v in self.sc['asked']:
            self.add(self.issued(t) - 1, lambda src=src, v=v: self.asked.__setitem__(src, v), 1)
        if self.hold:
            # What the held wait waits for stays away until then.
            for t, _, src, k, pol in self.sc['stops']:
                if t == self.hold[0]:
                    self.add(self.when(t) - (1 if src == 'flag' else 3), flag(k, 1 - pol) if src == 'flag' else pins([(k, 1 - pol)]), 2)

    def host(self, critical=None, at=None, fill=0):
        """The host: every word as early as it can, and every read as early as it can. Word or read number
        `critical` at clock `at`. Words behind the end of the scenario have the value `fill`."""
        sc, m = self.sc, self.m
        real = [(t, w) for t, w in zip(sc['took'], sc['words']) if w is not None]
        empty = [t for t, w in zip(sc['took'], sc['words']) if w is None] + [t for t, k, v in sc['fifo'] if k == 'txe' and v]
        last = 0
        for r in range(len(real) + 8):
            t, w = real[r] if r < len(real) else (sc['ticks'] + 1 << 30, fill)
            low = [self.issued(u) for u in empty if u <= t and (r == 0 or not real or u >= real[min(r, len(real)) - 1][0])]
            if 2 <= r < len(real) + 2:
                low.append(self.issued(real[r - 2][0]) + 1)
            if self.hold and t == self.hold[0]:
                low.append(self.issued(t) - 1)
            last = max([last] + low)
            if critical == ('word', r):
                last = at
            self.pushes.append([last, w])
        full = [t for t, k, v in sc['fifo'] if k == 'rxf' and v]
        self.pops = []
        for r, t in enumerate(sc['gave']):
            low = [self.issued(t) + 1]
            for u in full:
                before = sum(g < u for g in sc['gave'])
                if r in (before - 1, before - 2):
                    low.append(self.issued(u))
            self.pops.append(at if critical == ('read', r) else max(low))
        self.critical = critical

    def go(self, clocks, stop=None):
        """Run. `stop(pc)` ends the run at the issue of a later instruction."""
        m = self.m
        ev = sorted(self.events, key=lambda e: e[:3])
        q = 0
        last = None
        pushes, pops, popped = list(self.pushes), list(self.pops), 0
        given = len(pops)
        self.taken, self.stop, tx = set(), None, m.engines[0]
        self.end = None
        for c in range(clocks):
            if self.end is not None and c > self.end + 2:       # the edges of the last instruction too
                return self
            while q < len(ev) and ev[q][0] <= c:
                ev[q][3]()
                q += 1
            had, new = len(tx.tx), 0
            while pushes and pushes[0][0] <= c and m.host_push(0, pushes[0][1]):
                pushes.pop(0)
                new += 1
            if popped < given:
                if pops[popped] <= c and m.host_pop(0) is not None:
                    popped += 1
            elif m.engines[0].rx:
                m.host_pop(0)
            p = m.pad_out(0)
            if p != last:
                self.pads.append((c, p))
                last = p
            if c == START and self.sc['start']:
                for k, v in self.sc['start'].items():
                    setattr(tx, k, list(v) if isinstance(v, list) else v)
            m.step()
            if len(tx.tx) < had + new:
                self.taken.add(c)
            tr = m.trace
            if self.end is None and tr['engine'] == 0 and (tr['issue'] or tr['retire']):
                if stop and tr['issue'] and stop(c, tr['pc']):
                    self.end, self.stop = c, tr['pc']
                    stop = None
                    continue
                self.trace.append((c, tr['pc'], tr['issue'], tr['retire']))
        self.end = clocks if self.end is None else self.end
        return self


FILLS = (0x5A3CC3A5, 0, 0xFFFFFFFF, 0x0F81817E, 0xA5C35A3C)
LONG = 200_000          # clocks; a longer scenario runs with the whole part of DIV set to 1
WIGGLE = 400            # ticks behind the deadline in which the inputs may change
WINDOW = 3000           # ticks behind the deadline that are compared


class Case:
    """One deadline: the scenario, and the runs around it."""

    def __init__(self, cert, tm, sc, d, marks):
        self.cert, self.tm, self.sc, self.d = cert, tm, sc, d
        self.p, self.l = marks[0][1], sc['ticks']
        div = tm.div
        self.scaled = clock(sc['ticks'], div) > LONG
        self.div = 256 + (div & 255) if self.scaled else div
        self.n = self.l - self.p
        self.hold = None
        self.table = d['table']
        if self.table == 'give2':
            self.critical = 'read', len(sc['gave']) - 2
        else:
            self.critical = 'word', sum(w is not None for w in sc['words'])

    def run(self, offset, fill=FILLS[0], hold=None, upto=False, wiggle=False):
        r = Run(self.cert, self.sc, hold or self.hold, self.div)
        r.pushes, r.pops = [], []
        r.environment()
        if wiggle:
            # Behind the deadline the inputs change too, at the same ticks of the program in each run.
            # Some programs make an edge from the level that they read.
            for n in range(1, WIGGLE):
                t = r.at(self.l + n) + (offset >= 0)
                r.add(clock(t, self.div) - 3, lambda v=255 * (n >> 1 & 1): r.m.pad_in.__setitem__(0, v), 1)
        r.sl = r.when(self.l)
        r.sp = r.issued(self.p)
        r.host(self.critical, r.sl + offset, fill)
        end = clock(self.l + 400 + WINDOW, self.div)
        waits = self.tm.waits
        return r.go(r.sl + 1 if upto else end, lambda c, pc: c > r.sl and pc in waits)

    def good(self, r):
        """Whether the run was at P and at L when the scenario says so."""
        at = {c: pc for c, pc, i, _ in r.trace if i}
        done = {c: pc for c, pc, _, f in r.trace if f}
        return at.get(r.sl) == self.d['to'] and done.get(r.sp) == self.d['from']

    def phase(self):
        """Hold a wait before P so long that the way from P to L takes the fewest clocks it can."""
        want = self.n * self.div // 256
        have = lambda j: slot(self.l + j, self.div) - slot(self.p + j, self.div)
        if have(0) == want:
            return self.good(self.run(-1, upto=True)), True
        j = next(j for j in range(256) if have(j) == want)
        places = [t for t, w in zip(self.sc['took'], self.sc['words']) if w is not None and t <= self.p]
        places += [s[0] for s in self.sc['stops'] if s[0] <= self.p]
        for t in sorted(places, reverse=True)[:3] + sorted(places)[:2]:
            if self.good(self.run(-1, hold=(t, j), upto=True)):
                self.hold = t, j
                return True, True
        return self.good(self.run(-1, upto=True)), False

    def measure(self):
        ok, phase = self.phase()
        d = self.d
        res = {'table': d['table'], 'from': d['from'], 'to': d['to'], 'predicted': {'clocks': d['clocks'], 'late': d['late']},
               'ticks': self.n, 'shortest': self.n == d['ticks'], 'phase': phase, 'from_reset': not self.sc['start'], 'div': self.div, 'scaled': self.scaled}
        if not ok:
            return dict(res, error='the model is not where the scenario says')
        for fill, wiggle in [(x, False) for x in FILLS] + [(FILLS[0], True)] * (d['late'] == 'moves'):
            before, at, late = [self.run(o, fill, wiggle=wiggle) for o in (-2, -1, 0)]
            seen = self.compare(at, late)
            if d['late'] != 'moves' or seen['edges']:
                break
        res['measured'] = at.sl - 1 - at.sp
        same = (before.trace, before.pads) == (at.trace, at.pads)
        res['on_time'] = [self.holds(before), self.holds(at), same]
        res['late'] = seen
        return res

    def holds(self, r):
        """On time: the instruction at L does not wait, finds its word or its room."""
        L = [(c, i, f) for c, pc, i, f in r.trace if c >= r.sl and pc == self.d['to']][:1]
        if L != [(r.sl, 1, 1)]:
            return False
        return not self.failed(r)

    def failed(self, r):
        """What only the FIFO shows: a word that was not there, or one that was lost."""
        if self.d['late'] == 'loses':
            return bool(r.m.engines[0].rx_overflow)
        return self.d['late'] == 'misses' and r.sl not in r.taken

    def edges(self, r, since):
        """[(clock, pad, level)] of the pads that the program drives, from clock `since` on."""
        res, last = [], {}
        for c, (out, oe) in r.pads:
            for p in self.cert['pads']:
                v = timing.level(p, [0] * 18 + [out, 255, oe, 255])
                if last.get(p['pad']) != v:
                    last[p['pad']] = v
                    if c >= since:
                        res.append((c, p['pad'], v))
        return res

    def side_pads(self, pc):
        """The pads that the instruction at `pc` sets with its side-set."""
        side = sum(1 << (self.tm.cfg['side_base'] + i & 7) for i in range(self.tm.cfg['side_count'])) if self.tm.ins[pc]['ss_en'] else 0
        return {p['pad'] for p in self.cert['pads'] if any(x is not None and side >> x & 1 for x in (p['src'], p['oe']))}

    def compare(self, a, b):
        """What one clock later changes: the kind, and the number of pad edges that came one tick later."""
        k = a.sl
        if self.failed(b) and not self.failed(a):
            return {'kind': self.d['late'], 'edges': 0}
        if [(i, f) for c, pc, i, f in b.trace if c == k] == [(1, 0)]:       # the engine waits at L
            first = self.l + (self.hold[1] if self.hold else 0)
            later = {clock(t, self.div): clock(t + 1, self.div) for t in range(first, first + 700 + WINDOW)}
            want = [(later[k], self.d['to'], 0, 1)] + [(later[c], pc, i, f) for c, pc, i, f in a.trace if c > k]
            got = [e for e in b.trace if e[0] > k]
            cut = min(len(want), len(got)) if a.stop is None else len(want)
            now = self.side_pads(self.d['to'])
            stays = lambda e: e[0] == k + 2 and e[1] in now
            ea, eb = self.edges(a, k + 2), self.edges(b, k + 2)
            end = min(later.get(a.end, a.end), b.end) + 2
            we = [(later[c - 2] + 2, p, v) for c, p, v in ea if not stays((c, p, v)) and c - 2 in later]
            # The side-set pins of the next wait move at its first tick, whether it has to wait or not.
            last = self.side_pads(a.stop) if a.stop is not None and a.stop == b.stop and b.end == later.get(a.end) else ()
            inside = lambda e: e[0] < end or e[0] == end and e[1] in last
            we, ge = [e for e in we if inside(e)], [e for e in eb if not stays(e) and inside(e)]
            ok = cut > 0 and want[:cut] == got[:cut] and we == ge
            return {'kind': 'one tick later' if ok else 'other', 'edges': len(we) if ok else -1}
        nxt = lambda r: next((pc for c, pc, i, _ in r.trace if c > k and i), r.stop)
        if nxt(a) != nxt(b):
            return {'kind': 'branches', 'edges': 0}
        return {'kind': 'nothing', 'edges': 0}


def expected(late, seen):
    """Whether what was seen is what was predicted."""
    if late == 'moves':
        return seen['kind'] == 'one tick later' and seen['edges'] > 0
    if late == 'waits':
        return seen['kind'] == 'one tick later' and seen['edges'] == 0
    return seen['kind'] == late


def answer(cert, tm, sc, a, marks):
    """Moves the input edge over eight ticks and returns the shortest and longest time to the output edge."""
    div = 256 + (tm.div & 255) if clock(sc['ticks'], tm.div) > LONG // 4 else tm.div
    tw, te = marks[0][1], sc['ticks']
    d = tm.ins[a['wait']]
    name, own = int(a['edge'][:-1]), a['edge'][-1] == 'o'
    edges = [s for s in sc['stops'] if s[0] == tw]
    clocks = lambda n, up: 4 * (-(-n * div // 256) if up else n * div // 256)
    fixed = timing.IN_PAD + timing.OUT_PAD
    res = {'wait': a['wait'], 'edge': a['edge'], 'ticks': te - tw, 'div': div,
           'least': fixed + clocks(te - tw, False)}
    if not edges or d['name'] != 'wait':
        return dict(res, kind='asks again')
    res['most'] = fixed - 1 + clocks(te - tw + 1, True)
    span = 8 * 4 * -(-div // 256)
    seen = []
    _, _, src, k, pol = edges[0]
    for e in range(0, span, max(1, span // 256)):
        t0 = clock(tw, div) + 40 + e                 # the clock of the input edge at the pad
        ticks = next(j for j in range(1, 1 << 20) if clock(tw + j, div) >= t0 + 3)
        r = Run(cert, sc, (tw, ticks), div)
        r.pushes, r.pops = [], []
        r.environment()
        v = {'on': False}

        def change(m=r.m):
            m.pad_in[0] = m.pad_in[0] & ~(1 << k) | pol << k
        # Take the edge out of its place just before the tick, and put it at t0.
        r.events = [ev for ev in r.events if not (ev[1] == 1 and ev[0] == r.issued(tw) - 3)] + \
            [(r.issued(tw) - 3, 1, 0, others(r, sc, tw, k)), (t0, 3, 0, change)]
        r.host()
        r.go(r.when(te) + 3)
        # A wait with a time limit can end by itself before the edge comes. That is no answer to the edge.
        done = [c for c, pc, i, f in r.trace if pc == a['wait'] and f and c >= r.clock_of(tw)]
        if not done or done[0] < t0 + 3:
            continue
        at = [c for c, pc, i, f in r.trace if pc == name and (f if own else i) and c >= done[0]]
        # The instruction can come by earlier and write the level that is there already. That is no edge. If this run
        # has no edge there at all, because of its data, the last visit counts: the one that the scenario leads to.
        moved = {c for c, _ in r.pads}
        at = [c for c in at if c <= r.when(te)]
        edge = [c for c in at if c + timing.OUT_PAD in moved] or at[-1:]
        if edge:
            seen.append(edge[0] + timing.OUT_PAD - t0)
    return dict(res, kind='waits', runs=len(seen), seen=[min(seen), max(seen)] if seen else None)


def others(r, sc, tw, k):
    """The pins that this tick looks at besides pin k."""
    want = [(q, b) for t, p in sc['pins'] if t == tw for q, b in p if q != k]

    def f():
        for q, b in want:
            r.m.pad_in[0] = r.m.pad_in[0] & ~(1 << q) | b << q
    return f
