#!/usr/bin/env python3
"""The right byte at any timing: the link between which_byte.py and prove.py.

which_byte.py knows the register, but runs one timing. prove.py runs every timing, but
does not know the register. This file shows that timing cannot change what the program
does with its data.

1. The *data instructions* are found from the assembled words: every load and store of
   a data word, every branch on a value that comes from one, and every instruction
   whose result such an instruction uses.
2. which_byte.py writes down in which order they complete after each event on the
   buses. That gives an automaton: events in, data instructions out.
3. The search of prove.py runs next to the automaton. An instruction has to be the one
   that the automaton gives for the events so far, whatever the timing was. If it is
   not, the search stops with the trace. One case is left out: the search does not
   know the data, so right after a branch on a data word it also tries the way that
   which_byte.py rules out for every value that can be there. Up to that branch the
   program did the same with the same values, so it goes the same way.

So for the same events and the same values, the same instructions run on the same
operands, and the program picks the same byte. which_byte.py says that it is the right
one.
"""

import argparse
import os
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import golden
import liveness
import prove
import which_byte
from chameleon import isa

# What happens on the buses: S START, P STOP, W and R an address byte for a write and
# for a read, B another byte of the controller, k and n the device takes or refuses a
# byte, D a byte of the device, a and x the controller takes it or takes no more.
# The same order as `Event` in bus.hpp.
EVENTS = 'SPWRBknDax'


class NotTheSame(Exception):
    """The order is not a function of the events and the values."""


# ------------------------------------------------------------ 1. the data instructions
def data_instructions(program):
    """(note, branches): the addresses of the data instructions, and which of them are
    branches on a data word. The breakpoint slots count as one instruction.

    The slice goes backwards from every store of a data word and from the registers
    that the slots see, through every instruction that may have written an operand. It
    ends at a load, a constant or the pins. What the pins said is an event.

    Leaving out a branch cannot hide anything: if it changed the order, the automaton
    would have two ways without a data word that decides, and `check` refuses that."""
    words = dict(enumerate(program.words, program.base))
    labels = program.labels
    data = {labels[n] for n in prove.DATA if n in labels}
    slot0, miss, hit = (labels[n] for n in ('slot0', 'miss', 'hit'))
    slots = range(slot0, miss)
    code, _, effects = liveness.graph(words, program.base, data | {labels['halfbit']})

    # A node is an address with the return addresses above it, so that a return goes
    # back to its own call only.
    follow, todo = {}, [(program.base, ())]
    while todo:
        node = todo.pop()
        if node in follow:
            continue
        a, stack = node
        d = code[a]
        name, always = d['name'], d.get('cond', 0) == 0
        if a == slot0:                 # the host's code: any way through
            on = [(miss, stack), (hit, stack)]
        elif name == 'jmp':
            on = [(d['addr'], stack)] + [(a + 1, stack)] * (not always)
        elif name == 'call':
            on = [(d['addr'], stack + (a + 1,))] + [(a + 1, stack)] * (not always)
        elif name == 'ret':
            on = [(stack[-1], stack[:-1])] + [(a + 1, stack)] * (not always)
        else:
            on = [(a + 1, stack)]
        follow[node] = on
        todo += on
    arrive, todo = {n: set() for n in follow}, list(follow)
    while todo:
        node = todo.pop()
        writes = () if node[0] == slot0 else effects[node[0]][1] | ({'isr'} if code[node[0]]['name'] == 'in' else set())
        leave = {(n, by) for n, by in arrive[node] if n not in writes} | {(n, node[0]) for n in writes}
        for b in follow[node]:
            if not leave <= arrive[b]:
                arrive[b] |= leave
                todo.append(b)
    written = {}
    for (a, _), pairs in arrive.items():
        written.setdefault(a, set()).update(pairs)

    def sources(a):
        reads = {'x', 'y'} if a == slot0 else effects[a][0]
        return {by for n, by in written[a] if n in reads and code[by]['name'] != 'st'}
    pins = {a for a, d in code.items() if d['name'] == 'in' or d['name'] == 'mov' and d['src'] == 0}

    def behind(a):
        """Everything that the operands of `a` rest on, up to the pins."""
        found, todo = set(), [a]
        while todo:
            x = todo.pop()
            if x in pins:
                continue
            for y in sources(x) - found:
                found.add(y)
                todo.append(y)
        return found
    used = {a for a in written if a in code}
    stores = {a for a in used if code[a]['name'] == 'st' and code[a]['off'] in data}
    position = {a for a in used if code[a]['name'] == 'ld' and code[a]['off'] in data - {labels['byte']}}
    branches = {a for a in used - set(slots) if code[a]['name'] in ('jmp', 'ret') and code[a]['cond'] and behind(a) & position}
    note = stores | branches | {miss, hit}
    for a in stores | branches | {slot0}:
        # Of a value from the pins, only its copy counts. The rest is the event.
        note |= {b for b in behind(a) if b not in pins and not behind(b) & pins}
    # What the trace sends to the host does not come back.
    return {a for a in note if a not in slots}, branches


# ------------------------------------------------------------ 2. the automaton
class Automaton:
    """steps[n] = {symbol: next}. A symbol is an event, an address or 'slots'."""

    def __init__(self, first, routes, branches, miss, hit):
        # Every route is a chain of symbols from one place to the next.
        on, start = {}, {}
        for r, (place, log, after) in enumerate(routes):
            chain = [(r, k) for k in range(len(log))] + [('place', after)]
            start.setdefault(place, set()).add(chain[0])
            for k, symbol in enumerate(log):
                on[chain[k]] = (symbol, chain[k + 1])

        def close(nodes):
            found, todo = set(), list(nodes)
            while todo:
                n = todo.pop()
                if n in found:
                    continue
                found.add(n)
                if n[0] == 'place':
                    todo += start.get(n[1], ())
            return frozenset(found)
        begin = close({('place', first)})
        sets, todo, steps = {begin: 0}, [begin], {}
        while todo:
            here = todo.pop()
            ways = {}
            for n in here:
                if n in on:
                    ways.setdefault(on[n][0], set()).add(on[n][1])
            out = steps[sets[here]] = {}
            for symbol, nodes in ways.items():
                there = close(nodes)
                if there not in sets:
                    sets[there] = len(sets)
                    todo.append(there)
                out[symbol] = sets[there]
        # What the slots decide rests on values. Where which_byte.py shows that no
        # breakpoint can match, the search tries one all the same: it goes on as `miss`.
        for ways in steps.values():
            if 'slots' in ways:
                after = steps[ways['slots']]
                after.setdefault(hit, after[miss])
        self.steps = self.smallest(steps)
        self.branches = branches
        self.check(branches)

    @staticmethod
    def smallest(steps):
        """Joins the states from which the same can follow."""
        group = {n: 0 for n in steps}
        while True:
            names, new = {}, {}
            for n in steps:
                key = (group[n], tuple(sorted((str(s), group[m]) for s, m in steps[n].items())))
                new[n] = names.setdefault(key, len(names))
            if len(set(new.values())) == len(set(group.values())):
                break
            group = new
        # Numbers in the order of a walk from the start: the same for the same automaton.
        example, order, todo = {group[n]: n for n in steps}, {group[0]: 0}, [group[0]]
        for g in todo:
            for _, m in sorted((str(s), group[m]) for s, m in steps[example[g]].items()):
                if m not in order:
                    order[m] = len(order)
                    todo.append(m)
        return {n: {s: order[group[m]] for s, m in steps[example[g]].items()} for g, n in order.items()}

    def check(self, branches):
        """In every state, what comes next is one instruction, or an event, or one of
        several instructions right after a branch on a value."""
        into = {}
        for n, ways in self.steps.items():
            for s, m in ways.items():
                into.setdefault(m, set()).add(s)
        for n, ways in self.steps.items():
            events = [s for s in ways if s in tuple(EVENTS)]
            if events and len(events) < len(ways):
                raise NotTheSame('after %s comes %s' % (into.get(n), sorted(map(str, ways))))
            if not events and len(ways) > 1 and not all(s == 'slots' or s in branches for s in into[n]):
                raise NotTheSame('%s has %s behind it, and no data word decides' % (into[n], sorted(map(str, ways))))

    def lines(self, note):
        """The automaton for explore.cpp."""
        symbols = {s: k + 1 for k, s in enumerate(EVENTS)}
        out = []
        for s in ['slots'] + sorted(note):
            symbols[s] = len(symbols) + 1
            if s != 'slots':
                out.append('note %x %x' % (s, symbols[s]))
            if s in self.branches:
                out.append('branch %x 0' % symbols[s])
        out.append('slots_symbol %x 0' % symbols['slots'])
        out += ['go %x %x' % (n << 8 | symbols[s], m) for n, ways in sorted(self.steps.items()) for s, m in ways.items()]
        return out


def learn(source=prove.CURRENT, kinds=(True,)):
    """(automaton, data instructions, whether which_byte.py proves the program)."""
    proof = which_byte.Proof(source, kinds=kinds)
    proof.note, branches = data_instructions(proof.program)
    good = proof.prove()
    labels = proof.program.labels
    return Automaton(proof.first, proof.routes, branches, labels['miss'], labels['hit']), proof.note, good


# ------------------------------------------------------------ 3. every timing
def case_of(automaton, note, source=prove.CURRENT, slots='any', halfbit=20):
    case = prove.Case(source, slots, halfbit)
    labels = case.program.labels
    lines = automaton.lines(note)
    if slots != 'any':
        lines.append('range %x %x' % (labels['slot0'], labels['miss']))
    # What goes into `addr` and `ptr` has to be the byte that the controller sent.
    for a, d in ((a, isa.decode(w)) for a, w in case.words.items() if a in note):
        if d['name'] == 'st' and d['off'] in (labels['addr'], labels['ptr']):
            assert d['reg'] == 0
            lines.append('copy %x 0' % a)
    case.text += '\n'.join(lines) + '\n'
    return case


def place_name(names, a):
    near = max((b for b in names if b <= a), default=0)
    return '%s+%d' % (names.get(near, ''), a - near)


def describe(program, trace):
    """The events and data instructions of a trace."""
    names = {a: n for n, a in program.labels.items()}
    out = []
    for word in prove.events(trace).split():
        if word[0] == '@':
            word = '@' + place_name(names, int(word[1:], 16))
        if word[0] in '@#':
            out.append(word.lstrip('#'))
    return ' '.join(out)


def walk(explore, automaton, note, slots, seed):
    """A random run with real values, also run on the golden model. Here every branch
    has to go a way that the automaton has."""
    case = case_of(automaton, note, slots=slots)
    r = case.run(explore, walk=100000, seed=seed)
    return len(r['trace']), r.get('why') or golden.compare(case.program, case.words, r['trace'])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--long', action='store_true', help='all eight bits of a byte, and standard-mode devices')
    ap.add_argument('--jobs', type=int, default=min(4, os.cpu_count() or 1))
    args = ap.parse_args()
    good = True

    def report(ok, text):
        nonlocal good
        good = good and bool(ok)
        print(('ok    ' if ok else 'FAIL  ') + text, flush=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        both = [pool.submit(learn, prove.CURRENT, kinds) for kinds in ((True,), (False,))]
        (automaton, note, proved), (other, _, proved_too) = [j.result() for j in both]
    report(proved and proved_too, 'which_byte.py proves the program, with both kinds of breakpoint')
    report(automaton.steps == other.steps, 'both give the same order: %d data instructions, %d states' % (len(note), len(automaton.steps)))

    def search(explore, name, speed, **options):
        case = case_of(automaton, note, halfbit=speed['halfbit'])
        r = case.run(explore, **{n: v for n, v in speed.items() if n != 'halfbit'}, **options)
        empty = case.empty(r) if r['result'] == 'proved' else [r['why'], describe(case.program, r['trace'])] if 'why' in r else []
        words = {a: n for n, a in case.program.labels.items()}
        dropped = [place_name(words, int(a, 16)) for a in r.get('dropped', '').split()]
        return (r['result'] == 'proved' and not empty and r['nodes'] == len(automaton.steps),
                '%s: %s, %.1f million states, %d of %d states of the order, ruled out by the values after %s, %.0f s %s'
                % (name, r['result'], r['states'] / 1e6, r['nodes'], len(automaton.steps), dropped, r['time'], empty or ''))
    with tempfile.TemporaryDirectory() as folder:
        explore = prove.build(folder)
        with ThreadPoolExecutor(args.jobs) as pool:
            walks = [(s, k, pool.submit(walk, explore, automaton, note, s, k)) for s, k in (('every', 5), ('empty', 6))]
            bits = range(8) if args.long else (0, 7)
            jobs = [pool.submit(search, explore, 'fast mode, bit %d' % k, prove.FAST, follow=k) for k in bits]
            if args.long:
                jobs += [pool.submit(search, explore, 'fast mode, ' + n, prove.FAST, **{n: v})
                         for n, v in (('filter', 0), ('empty_transfer', 1))]
            for slots, _, j in walks:
                n, wrong = j.result()
                report(not wrong, 'the order holds on %d random slots of the golden model, stops at %s byte: %s'
                       % (n, {'every': 'every', 'empty': 'no'}[slots], wrong or 'yes'))
            for j in jobs:
                report(*j.result())
        for k in range(8) if args.long else ():        # one at a time: each needs about 8 GB
            report(*search(explore, 'standard mode, bit %d' % k, prove.STANDARD, follow=k))
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
