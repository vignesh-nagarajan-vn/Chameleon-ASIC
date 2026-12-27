"""Reads a rules file, finds the settings at which every rule holds, and names the one that
breaks first with the lines of the program that cause it."""

import tomllib
from fractions import Fraction
from math import ceil, inf
from pathlib import Path

from .. import asm, model
from .explore import Graph, Signal
from .limits import CLOCK_NS, Event, Setting, lines, paths

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FASTEST, SLOWEST = 256, 0xFFFFFF           # DIV 1.0, and the largest value of the register


class Rule:
    """from, to: events (limits.py). One of min, max (ns), or `in`: a list of [least, most].
    Each may differ by class of the bus. With bits = n the numbers are bit times of n ticks."""

    def __init__(self, d, klass):
        pick = lambda v: v.get(klass) if isinstance(v, dict) else v
        self.name, self.source = d['name'], d.get('source', '')
        self.start, self.end, self.nth = Event(d['from']), Event(d['to']), d.get('nth', 1)
        self.stop = [Event(e) for e in d.get('until', [])]
        self.bits = d.get('bits')
        low, high, ranges = pick(d.get('min')), pick(d.get('max')), pick(d.get('in'))
        self.used = not low is high is ranges is None
        self.ranges = ranges or [[-inf if low is None else low, inf if high is None else high]]
        self.ways, self.open = {}, False

    @property
    def bounded(self):
        return all(hi != inf for _, hi in self.ranges)

    def limits(self, div):
        if self.bits is None:
            return self.ranges
        bit = float(self.bits * 4 * Fraction(div, 256) * CLOCK_NS)
        return [[lo * bit, hi * bit] for lo, hi in self.ranges]


class Sheet:
    """A program with the rules of its bus, for one class of the bus. The class 'bench' stands
    for the rules that the program's chip test applies, on ideal wires."""

    def __init__(self, path, klass=None, source=None, pads=0):
        self.path, self.pads = Path(path), pads
        d = self.data = tomllib.loads(self.path.read_text(encoding='utf-8'))
        self.classes = d.get('classes', [''])
        self.klass = self.classes[0] if klass is None else klass
        pick = lambda v: v.get(self.klass, v.get(self.classes[0])) if isinstance(v, dict) else v
        file = ROOT / 'programs' / d['program']
        text = file.read_text(encoding='utf-8') if source is None else source
        self.text = text.split('\n')
        self.prog = asm.assemble(text)[0]
        cfg = {k: pick(v) for k, v in d.get('engine', {}).items()}
        self.nominal = cfg.get('div', FASTEST)
        self.config = model.EngineConfig(**cfg)
        self.config.apply_program(self.prog)
        self.signals = [Signal(name, **s) for name, s in d['signals'].items()]
        host, wires = d.get('host', {}), d.get('wires', {})
        self.graph_args = dict(tx=host.get('words'), tx_repeat=host.get('repeat', 0),
                               unknown_words=[self.prog.labels[n] + k for n, size in host.get('memory', {}).items()
                                              for k in range(size)])
        rise = [0, 0] if self.klass == 'bench' else pick(wires.get('rise', [0, 0]))
        # In whole clocks: the input flip-flops only look once per clock.
        self.rises = range(int(rise[0] / CLOCK_NS), ceil(rise[1] / CLOCK_NS) + 1)
        self.slow = [s.name for s in self.signals if s.drive != 'push']
        rules = d['bench']['rules'] if self.klass == 'bench' else d['rules']
        self.rules = [r for r in (Rule(x, self.klass) for x in rules) if r.used]

    def explore(self, words=None):
        self.graph = Graph(words or self.prog.words, self.config, self.signals, base=self.prog.base, **self.graph_args)
        for r in self.rules:
            longest = max(abs(x) for pair in r.ranges for x in pair if abs(x) != inf)
            tick = 1 / r.bits if r.bits else float(4 * CLOCK_NS * Fraction(self.nominal, 256))
            ticks = 2 * longest / tick + 64
            r.ways, r.open = paths(self.graph, r.start, r.end, r.stop, horizon=ticks, nth=r.nth,
                                   shortest=len(r.ranges) == 1 and r.ranges[0][1] == inf)
        return self

    # the times of a rule at one setting

    def times(self, r, div):
        """(ns, way) at both ends of what can happen, over every way and every rise time."""
        out = []
        # Two different lines: the first one may be the slowest and the second one the fastest.
        two = r.start.what == r.end.what == 'rise' and r.start.signal != r.end.signal
        for rise in self.rises:
            s = Setting(div, rise, self.slow, pads=self.pads)
            for key in r.ways:
                for up in (False, True):
                    first = None if not two else self.rises[0] if up else self.rises[-1]
                    out.append((float(s.time(r.start, r.end, key, up, first) * CLOCK_NS), key))
        return out

    def broken(self, r, div):
        """The worst (ns too short or too long, ns, way, limit), or None if the rule holds."""
        worst, ranges = None, r.limits(div)
        for ns, key in self.times(r, div):
            if any(lo - 1e-6 <= ns <= hi + 1e-6 for lo, hi in ranges):
                continue
            by, limit = min((lo - ns, lo) if ns < lo else (ns - hi, hi) for lo, hi in ranges)
            if worst is None or by > worst[0]:
                worst = (by, ns, key, limit)
        return worst

    def all_broken(self, div):
        return [(r, b) for r in self.rules if (b := self.broken(r, div))]

    def holds(self, div):
        return not any(self.broken(r, div) for r in self.rules)

    def edge(self, good, bad):
        """The last setting that holds on the way from good to bad, by halving."""
        while abs(good - bad) > 1:
            mid = (good + bad) // 2
            if self.holds(mid):
                good = mid
            else:
                bad = mid
        return good

    def limits(self):
        """dict: fastest and slowest DIV, and the rules that break one step beyond them."""
        res = {'open': [r.name for r in self.rules if r.open and r.bounded],
               'never': [r.name for r in self.rules if not r.ways],
               'assumes': sorted({w for r in self.rules if r.bounded for k in r.ways for w in k[2]})}
        start = self.nominal
        if not self.holds(start):
            slower = next((d for d in (start * k // 8 for k in range(9, 400)) if self.holds(d)), None)
            res['nominal'] = [self.story(r, b) for r, b in self.all_broken(start)]
            if slower is None:
                return dict(res, fastest=None, slowest=None)
            start = slower
        res['fastest'] = FASTEST if self.holds(FASTEST) else self.edge(start, FASTEST)
        res['slowest'] = None if self.holds(SLOWEST) else self.edge(start, SLOWEST)
        res['first'] = [self.story(r, b) for r, b in self.all_broken(res['fastest'] - 1)] if res['fastest'] > FASTEST else []
        res['last'] = [self.story(r, b) for r, b in self.all_broken(res['slowest'] + 1)] if res['slowest'] else []
        return res

    def line(self, addr):
        n = self.prog.src_lines[addr - self.prog.base]
        return n, self.text[n - 1].split(';')[0].strip()

    def story(self, r, b):
        by, ns, key, limit = b
        way = lines(r.ways[key])
        first, last = self.line(way[0]), self.line(way[-1])
        return dict(rule=r.name, source=r.source, ns=round(ns, 1), limit=limit, ticks=key[0],
                    waits=sorted(key[2]), sees=len(key[1]), start=first[0], end=last[0], line=last[1],
                    lines=sorted({self.line(a)[0] for a in way}))
