"""The tool against the golden model: programs with planted delays.

    python -m chameleon.speed.trial --count 20        20 variants of every program

A variant gets extra ticks, fewer ticks, or a `nop`, somewhere in its text. The tool reads its limit.
Then the golden model runs the variant with random data, and a second reading of the rules, which
looks at the wires only, measures every time. It shares the rules files with the tool and nothing
else: it knows no paths, no ticks and no DIV.

Asked at each limit: does the wire keep every rule there, and does it break one a step beyond?"""

import argparse
import json
import random
import re
import sys
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from .. import isa, model
from .check import FASTEST, HERE, Sheet

NS = 1000 / 60
TICKS = 5000                                 # how long each run is, four runs for each setting
MORE = 12                                    # and how often again when only the tool sees something
ANY_PIN = {'jmp', 'call', 'ret'}


class Wave:
    """Runs a program and keeps what happens on its wires: a list of
    (clock, 'drive', signal, old, new) and (clock, 'read', signal)."""

    def __init__(self, sheet, div, rise, rng, ticks, others, moves=1500, skip=True):
        self.names = {s.name: s for s in sheet.signals}
        self.rise = {s.name: rise.get(s.name, 0) for s in sheet.signals}
        m = model.Model()
        m.load(sheet.prog.words, sheet.prog.base)
        for a in sheet.graph_args['unknown_words']:
            m.mem[a] = rng.getrandbits(32)
        cfg = sheet.config
        m.engines[0].cfg = cfg
        cfg.div = div
        m.start_before(0)
        now = {n: self.level(s, 0, 0) for n, s in self.names.items()}
        since = {n: -10 ** 9 for n in now}
        outside = {n: 1 for n in now}
        self.log, last, pads = [], (0, 0), 0
        self.first = dict(now)
        e = m.engines[0]
        change = quiet = 0                     # quiet: nothing has happened since that clock
        while e.ticks < ticks and e.status == model.RUNNING or not e.ticks:
            c = m.cycle
            while len(e.tx) + len(m._host_tx[0]) < model.FIFO_DEPTH:      # the host never keeps it waiting
                m.host_push(0, rng.getrandbits(32) & rng.choice((~0, 0xFFFF, 0xFF, 15)) or 1)
            if e.rx:
                m.host_pop(0)
            if m.irqs:
                m.irqs.clear()
            at = m.pad_out(0)
            if at != last:
                last, quiet = at, c
                for n, s in self.names.items():
                    v = self.level(s, *at)
                    if v != now[n]:
                        self.log.append((c, 'drive', n, now[n], v))
                        now[n], since[n] = v, c
            if others and c >= change:
                quiet = c
                change = c + rng.randrange(1, max(2, moves))
                outside = {n: rng.random() < .7 for n in now}
            pads = 0
            for n, s in self.names.items():
                v = now[n]
                if v == 1 and s.drive != 'push' and c < since[n] + self.rise[n]:
                    v = 0
                if v == 'z' or (s.other and not at[1] >> s.pin & 1) or (s.other and s.drive != 'push' and v == 1):
                    v = v if v == 0 else int(outside[n])
                pads |= v << s.pin
            m.pad_in[0] = pads
            m.step()
            t = m.trace
            if t['tick']:
                quiet = c
            # Between two ticks the engine only counts. Take a long wait in one step.
            n = e.acc // 256 - 4
            if skip and n > 4 and c > quiet + 12 + max(self.rise.values()):
                if others:
                    n = min(n, (change - c) // 4 - 2)
                if n > 4:
                    e.acc -= 256 * n
                    m.cycle += 4 * n
                    m._in_hist[0] = [pads] * m.IN_LATENCY
            if t['engine'] == 0 and t['retire']:
                for pin in self.reads(isa.decode(m.mem[t['pc']]), cfg):
                    for n, s in self.names.items():
                        if s.pin == pin:
                            self.log.append((c - m.IN_LATENCY, 'read', n))
        # In the order of the program. A read takes what was on the pad 3 clocks before, so it can
        # belong to the time before an edge that the program made first.
        self.log.sort(key=lambda x: (x[0] - m.OUT_LATENCY, 0) if x[1] == 'drive' else (x[0] + m.IN_LATENCY, 1))

    @staticmethod
    def level(s, out, oe):
        o, e = out >> s.pin & 1, oe >> s.pin & 1
        if s.drive == 'open-drain pad':
            return int(not (e and not o))
        return o if e else 'z' if s.pull is None else s.pull

    @staticmethod
    def reads(d, cfg):
        name = d['name']
        if name in ANY_PIN and isa.CONDS[d['cond']] in ('pin', '!pin'):
            return [d['idx']]
        if name == 'wait' and isa.WAIT_SRCS[d['src']] == 'pin':
            return [d['arg'] & 7]
        if name == 'in' and isa.IN_SRCS[d['src']] == 'pins':
            return [cfg.in_base + i & 7 for i in range(min(d['n'] or 32, 8))]
        if name == 'mov' and isa.MOV_SRCS[d['src']] == 'pins':
            return range(8)
        return []


def happens(text):
    """'scl fall while cs low' as a test of one entry of the log."""
    m = re.match(r'(\w+) (\w+)(?: while (\w+) (\w+))?$', text)
    who, what, other, level = m.groups()

    def test(x, levels):
        if x[2] != who or (other and levels[other] != (level == 'high')):
            return False
        if x[1] == 'read' or what == 'sample':
            return x[1] == 'read' and what == 'sample'
        old, new = x[3], x[4]
        return dict(rise=old == 0 and new == 1, fall=old == 1 and new == 0, change=old != 'z' and new != 'z',
                    release=new == 'z', drive=old == 'z' and new != 'z')[what]
    return test, what == 'rise' and who


def measure(wave, rule):
    """Every time from `from` to `to` on the wires, in clocks."""
    start, slow_a = happens(rule['from'])
    end, slow_b = happens(rule['to'])
    stop = [happens(t)[0] for t in rule.get('until', [])]
    nth = rule.get('nth', 1)
    running, out, levels = [], [], dict(wave.first)
    for x in wave.log:
        is_start, is_end = start(x, levels), end(x, levels)
        if is_end:
            at = x[0] + (wave.rise[slow_b] if slow_b else 0)
            keep = []
            for t, n in running:
                if n == 1:
                    out.append(at - t)
                else:
                    keep.append((t, n - 1))
            running = keep
        elif any(s(x, levels) for s in stop) or (is_start and nth == 1):
            running = []
        if is_start:
            running.append((x[0] + (wave.rise[slow_a] if slow_a else 0), nth))
        if x[1] == 'drive':
            levels[x[2]] = x[4]
    return out


def allowed(rule, klass, div):
    pick = lambda v: v.get(klass) if isinstance(v, dict) else v
    low, high, some = pick(rule.get('min')), pick(rule.get('max')), pick(rule.get('in'))
    if low is None and high is None and some is None:
        return None
    unit = rule['bits'] * 4 * div / 256 * NS if 'bits' in rule else 1
    inf = float('inf')
    some = some or [[-inf if low is None else low, inf if high is None else high]]
    return [(a * unit, b * unit) for a, b in some]


def watch(sheet, div, rng, ticks):
    """The rules that the wires break, with the worst time, and how many times were measured."""
    broken, count = {}, 0
    slow = [s.name for s in sheet.signals if s.drive != 'push']
    lo, hi = sheet.rises[0], sheet.rises[-1]
    for k in range(4):
        # Two lines: both quick, both slow, then one of each. More lines: at random.
        rise = dict(zip(slow, ((lo, lo), (hi, hi), (lo, hi), (hi, lo))[k])) if len(slow) == 2 else \
            {n: (lo, hi)[k] if k < 2 else rng.choice((lo, hi)) for n in slow}
        others = k % 2 == 1
        wave = Wave(sheet, div, rise, rng, ticks, others, moves=max(40, div // 16))
        for rule in sheet.data['rules']:
            ranges = allowed(rule, sheet.klass, div)
            # When somebody else holds a line, the time has no upper end. The tool says so too.
            if ranges is None or (others and all(b != float('inf') for _, b in ranges)):
                continue
            for t in measure(wave, rule):
                count += 1
                if not any(a - .01 <= t * NS <= b + .01 for a, b in ranges):
                    broken.setdefault(rule['name'], t * NS)
    return broken, count


DELAY = re.compile(r'\s*\[(\d+)\]\s*$')


def plant(text, rng):
    """One change of the time a program takes. Returns (new text, what was done)."""
    rows = text.split('\n')
    code = [k for k, row in enumerate(rows)
            if (body := row.split(';')[0].strip()) and not body.startswith('.') and not body.endswith(':')]
    k = rng.choice(code)
    body = rows[k].split(';')[0].rstrip()
    m = DELAY.search(body)
    old = int(m[1]) if m else 0
    kind = rng.choice(('more', 'less', 'nop'))
    if kind == 'less' and not old:
        kind = 'more'
    if kind == 'nop':
        n = rng.randrange(0, 4)
        rows[k] = rows[k].split(';')[0].rstrip() + '\n        nop' + (' [%d]' % n if n else '')
        return '\n'.join(rows), 'line %d: a nop [%d] behind it' % (k + 1, n)
    new = max(0, old - rng.randrange(1, 3)) if kind == 'less' else old + rng.randrange(1, 5)
    rows[k] = DELAY.sub('', body) + (' [%d]' % new if new else '')
    return '\n'.join(rows), 'line %d: [%d] -> [%d]' % (k + 1, old, new)


def one(job):
    name, klass, k = job
    rng = random.Random('%s/%s/%d' % (name, klass, k))
    path = HERE / 'rules' / (name + '.toml')
    row = dict(program=name, bus=klass, variant=k)
    base = Sheet(path, klass)
    text, row['change'] = '\n'.join(base.text), 'none'
    if k:
        for _ in range(20):
            new, change = plant(text, rng)
            try:
                sheet = Sheet(path, klass, source=new)
                break
            except Exception:                    # a delay that does not fit next to a side-set
                continue
        else:
            return dict(row, result='no variant')
        row['change'] = change
    else:
        sheet = Sheet(path, klass)
    try:
        limits = sheet.explore().limits()
    except Exception as e:
        return dict(row, result='not read', why='%s: %s' % (type(e).__name__, e))
    row.update(fastest=limits['fastest'], slowest=limits['slowest'])
    asks = []
    nominal = sheet.nominal
    if limits['fastest'] is None:
        asks.append(('nominal', nominal))
    else:
        asks.append(('fastest', limits['fastest']))
        if limits['fastest'] > FASTEST:
            asks.append(('faster', max(FASTEST, min(limits['fastest'] - 1, int(limits['fastest'] * .97)))))
        if limits['slowest']:
            asks += [('slowest', limits['slowest']), ('slower', int(limits['slowest'] * 1.03) + 1)]
    row['asked'] = {}
    for what, div in asks:
        says = sheet.holds(div)
        broken, count = watch(sheet, div, rng, TICKS)
        for _ in range(MORE if not says else 0):           # it says bad: look longer for the case
            if broken:
                break
            broken, more = watch(sheet, div, rng, TICKS)
            count += more
        row['asked'][what] = dict(div=div, tool='good' if says else 'bad', wire='bad' if broken else 'good',
                                  measured=count, broken={k: round(v, 1) for k, v in broken.items()})
    return dict(row, result='read')


def summary(rows):
    count = Counter()
    for r in rows:
        for a in r.get('asked', {}).values():
            count[a['tool'], a['wire']] += 1
    return dict(variants=len(rows), read=sum(r['result'] == 'read' for r in rows), settings=sum(count.values()),
                good_good=count['good', 'good'], good_bad=count['good', 'bad'],
                bad_bad=count['bad', 'bad'], bad_good=count['bad', 'good'],
                times=sum(a['measured'] for r in rows for a in r.get('asked', {}).values()))


def main(argv=None):
    a = argparse.ArgumentParser(prog='python -m chameleon.speed.trial', description=__doc__.split('\n\n')[0])
    a.add_argument('program', nargs='*')
    a.add_argument('--count', type=int, default=10, help='variants of each program and bus')
    a.add_argument('--jobs', type=int)
    a.add_argument('--out')
    a = a.parse_args(argv)
    jobs = []
    for name in a.program or sorted(p.stem for p in (HERE / 'rules').glob('*.toml')):
        jobs += [(name, klass, k) for klass in Sheet(HERE / 'rules' / (name + '.toml')).classes
                 for k in range(a.count + 1)]
    jobs.sort(key=lambda j: zlib.crc32(repr(j).encode()))
    with ProcessPoolExecutor(a.jobs) as pool:
        rows = sorted(pool.map(one, jobs), key=lambda r: (r['program'], r['bus'], r['variant']))
    res = summary(rows)
    if a.out:
        with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
            f.write('{"summary": %s, "rows": [\n%s\n]}\n' % (json.dumps(res), ',\n'.join(map(json.dumps, rows))))
    for r in rows:
        for what, x in r.get('asked', {}).items():
            if x['tool'] != x['wire'] or not x['measured']:
                print(r['program'], r['bus'], r['variant'], r['change'], what, x)
        if r['result'] != 'read':
            print(r['program'], r['bus'], r['variant'], r['change'], r['result'], r.get('why'))
    print(res)
    return bool(res['good_bad'])


if __name__ == '__main__':
    sys.exit(main())
