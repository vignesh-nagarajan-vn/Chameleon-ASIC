"""How fast may the other side go? Programs that follow a clock from outside.

    python -m chameleon.speed.targets                 every program here, about 3 minutes
    python -m chameleon.speed.targets spi_target      one of them
    python -m chameleon.speed.targets --write         into targets.json and README.md. --check compares
    python -m chameleon.speed.targets --trial 10      planted delays, against the whole golden model

A sender has a speed of its own, and __main__ reads it from the code. A target has none: the
other side sets the clock, and the program has to be back in time to look at it. So this
tool lets the program and the bus run against each other and tries every timing.

The bus is a list of steps (buses.py): the levels it puts on the wires, and the shortest time
that it stays there. It may stay longer, by any number of clocks, at every step. The program
runs on the golden model's engine. A state is all that the engine holds, the step of the bus
and how long it has lasted. The search follows every state to every next one until nothing new
appears, so it covers messages of any number and pauses of any length.

What has to hold: every word that the program gives to the host is the one that was sent, no
word is missing, and every bit that the program sends is on the wire when the other side looks.
The data are all zeros with a single one, at every place, and all ones with a single zero: the
programs treat all bits alike, so a bit that is lost, doubled or moved shows.

The host is quick: it reads every word and has the next one ready."""
import argparse
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .. import isa
from ..asm import assemble
from ..model import FIFO_DEPTH, RUNNING, Engine, Model
from .buses import BUSES, Wrong

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
NS = 1000 / 60
ROWS, PAGE = HERE / 'targets.json', HERE / 'README.md'
START, END = '<!-- targets: written by targets.py -->', '<!-- end of targets -->'
FIELDS = ('pc', 'x', 'y', 'osr', 'osr_bits', 'isr', 'isr_bits', 'z', 'c', 't', 'stack', 'tmo', 'prev_in',
          'delay_left', 'stalled', 'wait_tmo', 'wait_cnt', 'mem_busy', 'mem_word', 'out', 'oe')


class Program:
    """One engine with its memory. Nothing here writes to that memory."""

    def __init__(self, bus, source=None):
        text = source or (ROOT / 'programs' / bus.path).read_text(encoding='utf-8')
        self.program = program = assemble(text)[0]
        self.text = text.split('\n')
        self.mem = [0] * 1024
        self.mem[program.base:program.base + len(program.words)] = program.words
        for label, words in bus.memory.items():
            at = program.labels[label]
            self.mem[at:at + len(words)] = words
        self.lanes, self.flags, self.cycle, self.irqs, self.trace, self.fetched = [], 0, 0, [], {}, [0]
        self.engine = e = Engine(self, 0)
        e.cfg.apply_program(program)
        e.cfg.update(div=0x100, **bus.config)
        e._load_reset_state()
        e.status = RUNNING
        self.reads = {}
        self.known = {}
        self.first = self.get()

    def get(self):
        e = self.engine
        return tuple(tuple(e.stack) if f == 'stack' else getattr(e, f) for f in FIELDS)

    def tick(self, state, pins, word):
        """(next state, word taken?, word pushed or None)"""
        key = state, pins, word
        if key not in self.known:
            e = self.engine
            for f, v in zip(FIELDS, state):
                setattr(e, f, list(v) if f == 'stack' else v)
            e.tx, e.rx = [word], []
            self.fetched[0] = self.mem[e.pc]
            e.cur = isa.decode(self.mem[e.pc])
            e.slot(pins, 0)
            if e.status != RUNNING:
                raise Wrong('stops at address %d' % e.pc)
            if e.mem_req:
                kind, address, _ = e.mem_req
                if kind != 'ld':
                    raise Wrong('takes the command for a write')
                e.mem_word, e.mem_req = self.mem[address], None
            self.known[key] = self.get(), not e.tx, e.rx[0] if e.rx else None
        return self.known[key]


def explore(program, bus, times, limit=3000000):
    """Every state. Returns (None, how many) or (Witness, how many)."""
    steps = bus.steps(times)
    start = (program.first, (0, 0), (program.first[-2], program.first[-1]), 0, 0, (), ())
    parent, todo = {start: None}, [start]
    while todo:
        new = []
        for state in todo:
            engine, now, late, step, age, due, replies = state
            try:
                following = []
                # Four clocks of the wires, up to the one that the engine sees at this tick, which is 3
                # clocks ago. A tick's output is on the wire 2 clocks after it, so what the last tick wrote
                # is still on its way (architecture.md section 5).
                wires = [(step, age, due, replies)]
                for clock in range(4):
                    into = [(w, at) for at in wires for w in bus.clock(steps, at, now)]
                    wires = list(dict.fromkeys(w for w, _ in into))
                seen = dict.fromkeys((w, bus.wire(steps[at[0]], now)) for w, at in into)
                for (step2, age2, due2, replies2), pins in seen:
                    for word in bus.words:
                        after, taken, pushed = program.tick(engine, pins, word)
                        d, r = due2, replies2
                        if pushed is not None:
                            if not d:
                                raise Wrong('gives the host %#x, and nothing was sent' % pushed)
                            if d[0] != pushed:
                                raise Wrong('gives the host %#x and not %#x' % (pushed, d[0]))
                            d = d[1:]
                        if taken and bus.replies:
                            r += word,
                        if len(d) > FIFO_DEPTH or len(r) > FIFO_DEPTH + 1:
                            raise Wrong('is a word behind')
                        following.append((after, late, (after[-2], after[-1]), step2, age2, d, r))
                        if not taken:
                            break
            except Wrong as e:
                return Witness(program, bus, steps, parent, state, str(e)), len(parent)
            for s in following:
                if s not in parent:
                    parent[s] = state
                    new.append(s)
        if len(parent) > limit:
            raise ValueError('more than %d states' % limit)
        todo = new
    seen = {s[3] for s in parent}
    if len(seen) != len(steps):
        raise ValueError('steps of the bus that never came: %s' % (set(range(len(steps))) - seen))
    return None, len(parent)


class Witness:
    """One way to go wrong: the list of states up to there."""

    def __init__(self, program, bus, steps, parent, state, reason):
        self.program, self.bus, self.steps, self.reason, self.path = program, bus, steps, reason, []
        while state is not None:
            self.path.append(state)
            state = parent[state]
        self.path.reverse()

    def line(self):
        """The step of the bus on every clock."""
        out = []
        for s, t in zip(self.path, self.path[1:]):
            _, now, _, step, age, due, replies = s
            ways = [((step, age, due, replies), ())]
            for _ in range(4):
                ways = [(w, how + (at[0],)) for at, how in ways for w in self.bus.clock(self.steps, at, now)]
            out += next(how for w, how in ways if w[:2] == t[3:5])
        return out

    def words(self):
        """The words that the program takes from the host, in this order."""
        out = []
        for s, t in zip(self.path, self.path[1:]):
            if t[6] and (len(t[6]) > len(s[6]) or t[3] != s[3] and t[6][-1:] != s[6][-1:]):
                out.append(t[6][-1])
        return out

    def late(self):
        """Where the program was too long: (ticks, first pc, last pc), from one wait to the next.
        For a word that comes out wrong the longest way near the end, else the last one."""
        p = self.program.program
        waits = {p.base + i for i, w in enumerate(p.words) if isa.decode(w)['illegal'] is None and isa.decode(w)['name'] == 'wait'}
        ways, since, first = [], None, None
        for n, s in enumerate(self.path[-80:]):
            pc = s[0][0]
            if pc in waits and not s[0][13]:
                if since is not None and n - since > 1:
                    ways.append((n - since, first, pc))
                since, first = n, pc
        if self.reason.startswith('gives') or not ways:
            return max(ways, default=(0, p.base, p.base))
        now = self.path[-1][0][0]
        return (len(self.path[-80:]) - 1 - since, first, now) if first != now else ways[-1]


def replay(program, bus, times, witness=None, seed=0, frames=60):
    """The same on the whole golden model, with its pads and FIFOs. What goes wrong first, or
    None. The timing is the witness's, then the shortest one, or random but never too short."""
    rng, steps = random.Random(seed), bus.steps(times)
    m = Model()
    m.mem[:] = program.mem
    e = m.engines[0]
    e.cfg = program.engine.cfg
    m.start_before(0)
    line, words = [], []
    if witness:                             # its first tick sees the wire 3 clocks before clock 0
        line, words = witness.line()[6:], witness.words()
    now, left, look, last, due, given, replies = 0, 60, False, (0, 0), [], [], []

    def lasts(s):
        extra = rng.random() < .3 and not witness
        return s.least + (rng.randrange(1, rng.choice((3, 9, 60))) if extra else 0)

    try:
        while frames:
            own, before = m.pad_out(0), now
            if line:
                now = line.pop(0)
                if now != before:
                    left = lasts(steps[now]) if not line else 1
            elif left <= 0:
                now = rng.choice(steps[now].to)
                left = lasts(steps[now])
            s, old = steps[now], steps[before]
            counts = s.after is None or bus.wire(s, own) >> s.after & 1
            if now != before:
                frames -= now < before
                if old.look and old.look[0] == 'reply' and old.look[3]:
                    replies.pop(0)
                if s.sent is not None:
                    due.append(s.sent)
                look = s.after is None or s.hold
            if s.look and look and counts:
                bus.check(s, own if s.hold else last, replies)    # as the clock rises, or while it is high
                look = s.hold
            left, last = left - bool(counts), own
            m.pad_in[0] = bus.wire(s, own)
            while len(e.tx) + len(m._host_tx[0]) < FIFO_DEPTH:
                given.append(words.pop(0) if words else rng.choice(bus.words))
                m.host_push(0, given[-1])
            if e.rx:
                word = m.host_pop(0)
                if not due or due[0] != word:
                    raise Wrong('gives the host %#x' % word)
                due.pop(0)
            if len(due) > FIFO_DEPTH + 1:
                raise Wrong('is a word behind')
            queued = len(e.tx) + len(m._host_tx[0])
            m.step()
            if len(e.tx) + len(m._host_tx[0]) < queued:
                word = given.pop(0)
                if bus.replies:
                    replies.append(word)
    except Wrong as problem:
        return str(problem)


def fastest(bus, names=None, program=None, low=4, high=130):
    """The shortest time in clocks, for all of `names` at once, at which nothing goes wrong. Then
    the way to go wrong one clock below it, and how many states there are at the limit."""
    program, names = program or Program(bus), names or bus.fast
    at = lambda n: dict(dict.fromkeys(bus.fast, 100), **bus.slow, **{f: n for f in names})
    good, bad, states, witness = None, low - 1, 0, None
    n = 24                                              # first up to a time that works, then in between
    while good is None or good - bad > 1:
        w, count = explore(program, bus, at(n))
        if w:
            bad, witness = n, w
            if n >= high:
                return None, w, 0
        else:
            good, states = n, count
        n = min(high, 2 * n) if good is None else (good + bad) // 2
    return good, witness, states


def row(name):
    bus = BUSES[name]
    program = Program(bus)
    clocks, witness, states = fastest(bus, None, program)
    ticks, first, last = witness.late()
    line = lambda pc: [n := program.program.src_lines[pc - program.program.base], program.text[n - 1].split(';')[0].strip()]
    out = {'program': bus.path, 'half': clocks, 'states': states, 'wrong': witness.reason, 'ticks': ticks,
           'from': line(first), 'to': line(last)}
    for f in bus.fast:
        out[f] = fastest(bus, (f,), program)[0]
    return out


def table(rows):
    out = ['| Program | Low and high at least | So the clock may be | Low alone | High alone | One clock less, and it | Too long between |',
           '|---|---|---|---|---|---|---|']
    ns = lambda n: '%d ns' % round(n * NS)
    for name, r in rows.items():
        program, _, what = name.partition(', ')
        out.append('| `%s`, %s | %s (%d clocks) | %.2f MHz | %s | %s | %s | %d: `%s` and %d: `%s` |' % (
            program, what, ns(r['half']), r['half'], 30 / r['half'], ns(r['low']), ns(r['high']), r['wrong'], *r['from'], *r['to']))
    return '\n'.join(out)


def variant(name, seed):
    """One planted `nop` at a random line. What the tool says, and what the model does there."""
    bus = BUSES[name]
    rng = random.Random('%s/%d' % (name, seed))
    text = (ROOT / 'programs' / bus.path).read_text(encoding='utf-8').split('\n')
    lines = sorted({n for n, w in zip(assemble('\n'.join(text))[0].src_lines, range(999))})
    at = rng.choice(lines[2:-1])
    source = '\n'.join(text[:at - 1] + ['    nop'] * rng.choice((1, 1, 2)) + text[at - 1:])
    program = Program(bus, source)
    clocks, witness, _ = fastest(bus, None, program)
    times = lambda n: dict(bus.slow, **{f: n for f in bus.fast})
    if clocks is None:
        return name, at, None, None, replay(program, bus, times(130), witness) is not None
    fine = [replay(program, bus, times(clocks), None, k) for k in range(4)] == [None] * 4
    return name, at, clocks, fine, replay(program, bus, times(clocks - 1), witness) is not None


def trial(count):
    """Is the limit right for programs with a planted delay? Both sides of it are tried."""
    rows = {n: json.loads(ROWS.read_text(encoding='utf-8'))[n]['half'] for n in BUSES}
    with ProcessPoolExecutor() as pool:
        got = list(pool.map(variant, *zip(*[(n, k) for n in BUSES for k in range(count)])))
    slower = sum(c is None or c > rows[n] for n, _, c, _, _ in got)
    print('%d programs with a planted delay. %d are slower than before, %d as fast.' % (len(got), slower, len(got) - slower))
    limits = [g for g in got if g[2] is not None]
    print('At the limit, random timings on the whole model: %d of %d without a fault.' % (sum(g[3] for g in limits), len(limits)))
    print('One clock below, the timing that the tool names: %d of %d go wrong.' % (sum(g[4] for g in got), len(got)))
    for g in got:
        if g[3] is False or not g[4]:
            print('  ', g)
    return any(g[3] is False or not g[4] for g in got)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('names', nargs='*', help='the beginning of a name')
    p.add_argument('--write', action='store_true')
    p.add_argument('--check', action='store_true')
    p.add_argument('--trial', type=int)
    o = p.parse_args()
    if o.trial:
        return trial(o.trial)
    names = [n for n in BUSES if not o.names or n.startswith(tuple(o.names))]
    with ProcessPoolExecutor() as pool:
        rows = dict(zip(names, pool.map(row, names)))
    print(table(rows))
    page = PAGE.read_text(encoding='utf-8')
    new = page[:page.index(START) + len(START)] + '\n\n' + table(rows) + '\n\n' + page[page.index(END):]
    if o.write:
        PAGE.write_text(new, encoding='utf-8', newline='\n')
        ROWS.write_text(json.dumps(rows, indent=1) + '\n', encoding='utf-8', newline='\n')
    if o.check:
        old = json.loads(ROWS.read_text(encoding='utf-8'))
        for r in [*old.values(), *rows.values()]:       # any edit of a program changes this, and no limit
            r.pop('states', None)
        return (page != new or old != rows) and 'targets.json or README.md is stale: run it with --write'


if __name__ == '__main__':
    sys.exit(main())
