"""The rules of a bus, applied to every path of a program.

A rule says how long it may take from one event on the wires to the next one:
    from = "scl fall"   to = "scl rise"   min = 1300        (ns)
Events: "<signal> rise|fall|change|release|drive|sample", with "while <other> high|low" after
it if the level of another signal matters.

Time on a wire comes from three things (docs/architecture.md section 5):
    a tick lasts DIV slots of 4 clocks. With a fractional DIV, n ticks take floor(n DIV) or
        ceil(n DIV) slots
    an engine's output is on the pad 2 clocks after its slot
    an engine reads what was on the pad 3 clocks before its slot, more with a glitch filter
A line with a pull-up rises some time after it is released. `rise` gives that time in ns.
"""

import math
import re
from fractions import Fraction
from heapq import heappop, heappush

CLOCK_NS = Fraction(1000, 60)
OUT, IN = 2, 3
MANY = 200000

EVENT = re.compile(r'(\w+) (rise|fall|change|release|drive|sample)(?: while (\w+) (high|low))?$')


class Event:
    def __init__(self, text):
        m = EVENT.match(text)
        if not m:
            raise ValueError('not an event: %r' % text)
        self.text, self.signal, self.what, self.other, self.level = text, m[1], m[2], m[3], m[4]

    def hit(self, step, levels):
        """levels: before the step."""
        if step[1] != self.signal:
            return False
        if self.other and levels[self.other] != (self.level == 'high'):
            return False
        if step[0] == 'sample':
            return self.what == 'sample'
        if step[0] != 'pin' or self.what == 'sample':
            return False
        old, new = levels[self.signal], step[2]
        return {'rise': (old, new) == (0, 1), 'fall': (old, new) == (1, 0), 'change': 'z' not in (old, new),
                'release': new == 'z', 'drive': new != 'z' and old == 'z'}[self.what]

    def shift(self, setting, rise):
        """Clocks from the engine's slot to the event on the wire."""
        if self.what == 'sample':
            return -IN - setting.pads - setting.filters.get(self.signal, 0)
        return OUT + setting.pads + (rise if self.what == 'rise' and self.signal in setting.slow else 0)


def paths(graph, start, end, stop=(), horizon=None, nth=1, shortest=False, limit=MANY):
    """Every different way from `start` to the next `end`. Returns (ways, open).

    With shortest = True only the quickest way to each place is followed.
    With nth = 2 it is the second `end` after `start`, whatever lies between.

    ways: (ticks, sees, waits) -> the addresses on one such way. `sees` holds the age
    of the line at each wait for a level the engine has set itself, `waits` the others it waits for.
    open: True if some way takes more than `horizon` ticks. Such a way is not followed."""
    names = [s.name for s in graph.signals]
    levels_at = lambda i: dict(zip(names, graph.levels(graph.nodes[i].out, graph.nodes[i].oe)))
    ways, is_open, todo, seen = {}, False, [], {}

    def follow(steps, levels, cost, trail, nxt):
        """The rest of an edge, from the state `levels`. Then the node behind it is next."""
        nonlocal is_open
        ticks, sees, waits, left = cost
        for s in steps:
            if s[0] == 'ticks':
                ticks += s[1]
            elif s[0] == 'see':
                sees += (s[2],)
            elif s[0] == 'wait':
                if not shortest:
                    waits |= {s[1] + ' ' + str(s[2])}
            elif end.hit(s, levels) and left == 1:
                ways.setdefault((ticks, sees, waits), trail)
                return
            elif end.hit(s, levels):
                left -= 1
                if s[0] == 'pin':
                    levels[s[1]] = s[2]
            elif (nth == 1 and start.hit(s, levels)) or any(e.hit(s, levels) for e in stop):
                return
            elif s[0] == 'pin':
                levels[s[1]] = s[2]
        cost = (ticks, sees, waits, left)
        if horizon is not None and ticks > horizon:
            is_open = True
        elif nxt is not None:
            place = (nxt, sees, left) if shortest else (nxt, cost)
            if seen.get(place, ticks + 1) > ticks:
                seen[place] = ticks
                heappush(todo, (ticks, len(seen), nxt, cost, trail))
                if len(seen) > limit:
                    raise OverflowError('more than %d ways from "%s" to "%s"' % (limit, start.text, end.text))

    for i, edges in enumerate(graph.edges):
        for steps, nxt in edges:
            levels = levels_at(i)
            for k, s in enumerate(steps):
                hit = s[0] in ('pin', 'sample') and start.hit(s, levels)
                if s[0] == 'pin':
                    levels[s[1]] = s[2]
                if hit:
                    follow(steps[k + 1:], dict(levels), (0, (), frozenset(), nth), (None, graph.nodes[i].pc), nxt)
    while todo:
        ticks, _, node, cost, trail = heappop(todo)
        if shortest and seen[node, cost[1], cost[3]] < ticks:
            continue
        for steps, nxt in graph.edges[node]:
            follow(steps, levels_at(node), cost, (trail, graph.nodes[node].pc), nxt)
    return ways, is_open


def lines(trail):
    out = []
    while trail:
        trail, pc = trail
        out.append(pc)
    return out[::-1]


class Setting:
    """One choice of DIV (in 1/256), of the clocks a released line needs to rise, and of the
    clocks that every pad adds in each direction."""

    def __init__(self, div, rise=0, slow=(), filters=None, pads=0):
        self.div, self.rise, self.slow, self.filters, self.pads = Fraction(div, 256), rise, slow, filters or {}, pads

    def ticks(self, n, up):
        """Clocks of n ticks: the least or the most."""
        t = n * self.div
        return 4 * (math.ceil(t) if up else math.floor(t))

    def time(self, start, end, key, up, rise_start=None):
        """Clocks from start to end on one way. `rise_start` is the rise time of the first line
        when it is not the same as that of the second."""
        ticks, sees, _ = key
        seen = OUT + IN + 2 * self.pads + self.rise + max(self.filters.values(), default=0)
        need, late = math.ceil(Fraction(seen) / (4 * self.div)), 0
        for age in sees:                          # the engine goes on when it sees the line high
            late += max(0, need - age - late)
        return (self.ticks(ticks + late, up) + end.shift(self, self.rise)
                - start.shift(self, self.rise if rise_start is None else rise_start))
