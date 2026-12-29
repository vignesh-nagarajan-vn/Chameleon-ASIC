#!/usr/bin/env python3
"""Does programs/i2c_break ever damage an I2C bus? A search over every reachable state
of the assembled program between a controller and a device that may do everything I2C
allows (bus.hpp). See breakpoints.md for the theorem and what it leaves out.

    python3 formal/breakpoints/prove.py            about a minute
    python3 formal/breakpoints/prove.py --long     every bit of a byte, both speeds
    ... --positions                                the program with the table of wirebreak.positions
"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, HERE)

from chameleon import asm, wirebreak  # noqa: E402
import golden  # noqa: E402
import liveness  # noqa: E402

CURRENT = os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham')
OLD = {c: os.path.join(HERE, 'old', 'before_%s.cham' % c) for c in ('75a9e49', '5479b8b', '30d0827', '89e6339')}
FAST = {'halfbit': 20}
STANDARD = {'halfbit': 75, 'standard': 1}
# The data words of the program and the bits of them that the search keeps. The
# others are unknown whenever the program reads them: which_byte.py is about those.
DATA = {'phase': 0xFFFFFFFF, 'byte': 0xFF, 'addr': 1, 'ptr': 0, 'owner': 0, 'reg': 0, 'pos': 0, 'index': 0, 'key': 0}
# With `wirebreak.positions` an address is the place in a table, so that it has 8 bits is kept too.
TABLE_DATA = DATA | {'byte': 0xFFFFFFFF, 'addr': 0xFFFFFF01}
COUNTS = ('starts', 'stops', 'broken_off', 'refused', 'reads', 'writes')


def build(folder):
    out = os.path.join(folder, 'explore')
    subprocess.run(['g++', '-O3', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-o', out,
                    os.path.join(HERE, 'explore.cpp')], check=True)
    return out


class Case:
    """One program, prepared for explore.cpp. `slots` is what the breakpoint slots hold:
    'empty', 'every' byte, or 'any': code that takes any time and picks any byte. `positions`: with
    the table of `wirebreak.positions`."""

    def __init__(self, source=CURRENT, slots='any', halfbit=20, positions=False):
        with open(source, encoding='utf-8') as f:
            self.program = p = asm.assemble(f.read())[0]
        self.words = dict(enumerate(p.words, p.base))
        self.words[p.labels['halfbit']] = halfbit
        if slots == 'every':
            base, words = wirebreak.every_byte(p, 0)
            self.words.update(enumerate(words, base))
        kept, table = TABLE_DATA if positions else DATA, p.base + len(p.words) + wirebreak.POSITIONS - 128
        if positions:
            for base, words in wirebreak.positions(p, p.base + len(p.words)):
                self.words.update(enumerate(words, base))
        data = [p.labels[n] for n in DATA if n in p.labels]
        dead = liveness.dead(self.words, p.base, data + [p.labels['halfbit'], table])
        region = range(p.labels['slot0'], p.labels['miss']) if slots == 'any' else ()
        # What the search has to run through: all but the start-up and the slots.
        slots_at = range(p.labels['slot0'], p.labels['miss'])
        self.code = {a for a in dead if a >= p.labels['idle'] and a not in slots_at}
        names = {n: b for n, b in liveness.BITS.items()} | {a: 256 << k for k, a in enumerate(data)}
        lines = ['entry %x 0' % p.base]
        lines += ['word %x %x' % w for w in sorted(self.words.items())]
        lines += ['data %x %x' % (p.labels[n], keep) for n, keep in kept.items() if n in p.labels]
        lines += ['dead %x %x' % (a, sum(names.get(n, 0) for n in d)) for a, d in dead.items()]
        lines.append('byte %x 0' % p.labels['byte'])
        if positions:
            lines.append('table %x 0' % table)
        if slots == 'any':
            lines += ['slots %x %x' % (p.labels['slot0'], p.labels['miss']), 'hit %x 0' % p.labels['hit']]
        self.text = '\n'.join(lines) + '\n'
        self.stops = slots != 'empty'

    def run(self, explore, **options):
        with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f:
            f.write(self.text)
        t = time.time()
        r = subprocess.run([explore, f.name] + ['%s=%d' % o for o in options.items()], capture_output=True, text=True)
        os.unlink(f.name)
        if r.returncode and not options.get('walk'):
            raise RuntimeError(r.stderr or 'explore ended with %d: not enough memory?' % r.returncode)
        out = {'time': time.time() - t, 'trace': []}
        for line in r.stdout.splitlines():
            name, _, rest = line.partition(' ')
            if name == 'slot':
                out['trace'].append(line)
            else:
                out[name] = int(rest) if rest.isdigit() else rest
        return out

    def empty(self, result):
        """Reasons not to trust a proof: something that it never tried."""
        missing = [n for n in COUNTS + (('breaks', 'edits') if self.stops else ()) if not result[n]]
        not_run = self.code - {int(a, 16) for a in result['ran'].split()}
        if self.stops is False:
            not_run -= {self.program.labels['hit'], self.program.labels['hit'] + 1}
        return missing + ['address %d never runs' % a for a in sorted(not_run)]


def events(trace):
    """What the two buses saw: S and P upstream, s, p and bits downstream."""
    return ' '.join(' '.join(line.split()[11:]) for line in trace if len(line.split()) > 11)


def example(explore, source, **options):
    """A counterexample with every bit known, run again on the golden model."""
    case = Case(source, 'empty')
    r = case.run(explore, example=1, states=3000000, **options)
    if r['result'] != 'broken':
        return r['result'], '', None
    # The last slot is the one that breaks the rule.
    return r['why'], events(r['trace']), golden.compare(case.program, case.words, r['trace'][:-1])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--long', action='store_true')
    ap.add_argument('--positions', action='store_true')
    ap.add_argument('--jobs', type=int, default=min(4, os.cpu_count() or 1))
    args = ap.parse_args()
    good = True

    def report(text, ok):
        nonlocal good
        good = good and ok
        print(('ok    ' if ok else 'FAIL  ') + text, flush=True)

    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(args.jobs) as pool:
        explore = build(folder)

        def prove(name, slots, speed, **options):
            case = Case(slots=slots, halfbit=speed['halfbit'], positions=args.positions)
            r = case.run(explore, **{k: v for k, v in speed.items() if k != 'halfbit'}, **options)
            problems = case.empty(r) if r['result'] == 'proved' else [r.get('why', ''), events(r['trace'])]
            return ('%s: %s, %.1f million states, %.0f s %s' % (name, r['result'], r['states'] / 1e6, r['time'], problems or ''),
                    r['result'] == 'proved' and not problems)

        def walk(slots, seed):
            case = Case(slots=slots, positions=args.positions)
            r = case.run(explore, walk=100000, seed=seed)
            wrong = r.get('why') or golden.compare(case.program, case.words, r['trace'])
            return 'the search engine is the golden model on %d slots: %s' % (len(r['trace']), wrong or 'the same'), not wrong

        def old(commit, **options):
            why, seen, wrong = example(explore, OLD[commit], **options)
            return ('the program before %s breaks a bus %s\n        %s: %s' % (commit, options or '', why, seen),
                    bool(seen) and wrong is None)

        jobs = [pool.submit(old, c, **o) for c in OLD if not args.positions for o in ({}, {'break_ninth': 0})
                if not (c == '89e6339' and o)]         # this one has only the fault in the ninth clock
        jobs += [pool.submit(walk, 'every', 1), pool.submit(walk, 'empty', 2)]
        bits = range(8) if args.long else (0, 7)
        jobs += [pool.submit(prove, 'any breakpoints, fast mode, bit %d' % k, 'any', FAST, follow=k) for k in bits]
        jobs += [pool.submit(prove, 'no breakpoint, fast mode, bit %d' % k, 'empty', FAST, follow=k)
                 for k in (bits if args.long else (0,))]
        if args.long:
            jobs += [pool.submit(prove, 'any breakpoints, fast mode, ' + n, 'any', FAST, **{n: v})
                     for n, v in (('filter', 0), ('empty_transfer', 1))]
        for j in jobs:
            report(*j.result())
    if args.long:                      # one at a time: each needs about 7 GB
        with tempfile.TemporaryDirectory() as folder:
            explore = build(folder)
            for k in range(8):
                report(*prove('any breakpoints, standard mode, bit %d' % k, 'any', STANDARD, follow=k))
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
