"""The two report endpoints of the USB breakpoint program (programs/usb_break): does the
computer get the reports of one, whatever the other does?

    python3 formal/usb/endpoints.py            # half a minute
    python3 formal/usb/endpoints.py --long     # with 60 random runs of the golden model

statement.md says what is claimed, cable.cpp has the search, and golden.py puts the
program on the golden model between a computer and a device.
"""

import argparse
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'formal', 'breakpoints')]

import golden  # noqa: E402
import liveness  # noqa: E402
from chameleon import asm, isa  # noqa: E402

CURRENT = golden.PROGRAM
OLD = os.path.join(HERE, 'old', 'before_a4a4e3a.cham')
PATCH = os.path.join(HERE, 'candidate.patch')
KINDS = {'other_forgotten': 'the computer stops asking for the other endpoint',
         'asked_in_turn': 'the computer never asks twice for the other endpoint before it asks for this one',
         'no_errors': 'the computer asks as it likes, no packet is lost and nothing is held',
         'at_all': 'the computer asks as it likes'}
# The shortest time from one packet to the next, in clocks, less the 5 ticks of a loop that
# looks for it: after the PID of an ACK its end of 3 bits, a gap of 2, then SYNC and PID.
PACKET = (3 + 2 + 16) * golden.BIT - 5 * 4
STEPS = 6                     # the same number in cable.cpp


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def candidate():
    """The program with the repair that the README of this folder proposes, or None."""
    with tempfile.TemporaryDirectory() as folder:
        out = os.path.join(folder, 'usb_break.cham')
        r = subprocess.run(['patch', '-s', '-o', out, CURRENT, PATCH], capture_output=True)
        return None if r.returncode else read(out)


def build(folder):
    out = os.path.join(folder, 'cable')
    subprocess.run(['g++', '-O2', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-o', out,
                    os.path.join(HERE, 'cable.cpp')], check=True)
    return out


class Case:
    def __init__(self, source=None):
        programs = {p.name: p for p in asm.assemble(source or read(CURRENT))}
        up, down = programs['usb_break_up'], programs['usb_break_down']
        self.labels = down.labels
        self.where = {'%s%s' % ('' if p is up else 'down.', n): a for p in (up, down) for n, a in p.labels.items()}
        words = {}
        for p in programs.values():
            words.update(enumerate(p.words, p.base))
        looks = [a for a in range(self.labels['look'], self.labels['look'] + 16)
                 if isa.decode(words[a])['name'] == 'jmp' and isa.decode(words[a])['cond'] == 2]
        lines = ['up %x' % up.config()['entry'], 'down %x' % down.config()['entry'], 'look %x' % looks[0]]
        lines += ['%s %x' % (n, self.labels[n]) for n in ('slot0', 'pass', 'hit')]
        lines += ['word %x %x' % w for w in sorted(words.items())]
        self.code = set()
        for p in (up, down):
            entry, end = p.config()['entry'], [p.base + len(p.words)]
            follow = liveness.graph(words, entry, end)[1]
            todo, dead = [entry], liveness.dead(words, entry, end)
            if p is down:             # only the code of a breakpoint goes there
                todo.append(self.labels['hit'])
                assert dead[self.labels['slot0']] <= dead[self.labels['hit']]
            while todo:
                a = todo.pop()
                if a not in self.code:
                    self.code.add(a)
                    lines.append('dead %x %x' % (a, sum(liveness.BITS.get(n, 0) for n in dead[a])))
                    todo += follow[a]
        self.text = '\n'.join(lines) + '\n'

    def places(self, addresses):
        """The labels before these addresses, with the number of instructions behind each."""
        names = {a: n for n, a in self.where.items()}
        count = {}
        for a in addresses:
            name = names[max(b for b in names if b <= a)]
            count[name] = count.get(name, 0) + 1
        return ', '.join('%s %d' % c for c in count.items()) or 'none'

    def _run(self, cable, *args):
        with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f:
            f.write(self.text)
        try:
            return subprocess.run([cable, f.name, *map(str, args)], capture_output=True, text=True).stdout
        finally:
            os.unlink(f.name)

    def run(self, cable, limit=60_000_000, *more):
        """{'states', 'complete', 'lost': text, 'starved': {(endpoint, kind): trace or None}}"""
        r, trace = {'starved': {}, 'lost': None}, None
        for line in self._run(cable, limit, *more).splitlines():
            word = line.split()
            if line[0] == ' ':
                trace.append(line)
            elif word[0] == 'error':
                raise RuntimeError(line)
            elif word[0] == 'states':
                r['states'], r['complete'] = int(word[1]), word[5] == '1'
            elif word[0] == 'longest':
                r['longest'] = int(word[1])
            elif word[0] == 'not_reached':
                r['not_reached'] = [int(a, 16) for a in word[1:]]
            elif line == 'lost 1':
                trace = r['lost'] = []
            elif word[0] == 'starved':
                trace = []
                r['starved'][int(word[1]), word[2]] = trace if word[3] != '0' else None
        return r

    def follow(self, cable, lines):
        """None if a run of the golden model is a run of the search, or the first difference."""
        with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f:
            f.write('\n'.join(lines) + '\n')
        try:
            text = self._run(cable, 'follow', f.name)
        finally:
            os.unlink(f.name)
        return None if text.startswith('follows') else text or 'nothing came back'


def compare(cable, seed, clocks=400_000):
    """One random run of the golden model. Returns (difference or None, instructions, reports, stops)."""
    g = golden.anything(random.Random(seed), clocks)
    lines = g.recorded()
    given = sum(who == 'chip to computer' and text.startswith('DATA') for _, who, text in g.log)
    return Case().follow(cable, lines), len(lines), given, lines.count('host')


def holds(result, kinds=KINDS):
    return result['complete'] and result['lost'] is None and not any(result['starved'][e, k] for e in (1, 2) for k in kinds)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--long', action='store_true', help='60 random runs of the golden model')
    ap.add_argument('--control', type=int, metavar='STATES',
                    help='also with requests on endpoint 0, for as many states as that')
    args = ap.parse_args()
    good = True

    def report(ok, text):
        nonlocal good
        good = good and bool(ok)
        print(('ok    ' if ok else 'FAIL  ') + text, flush=True)
    with tempfile.TemporaryDirectory() as folder, ProcessPoolExecutor() as pool:
        cable = build(folder)
        runs = [pool.submit(compare, cable, seed) for seed in range(60 if args.long else 8)]
        now = Case().run(cable)
        report(now['complete'] and now['lost'] is None,
               '%d states. No report is lost, and none is given as the other endpoint' % now['states'])
        for kind in ('other_forgotten', 'asked_in_turn'):
            report(holds(now, [kind]), 'an endpoint that is asked for again and again gets its reports if ' + KINDS[kind])
        trace = now['starved'][1, 'no_errors'] or now['starved'][1, 'at_all']
        if not trace:
            report(holds(now), 'an endpoint that is asked for again and again gets its reports. Nothing else is assumed')
        else:
            print('FAULT it does not if %s:' % KINDS['no_errors'])
            print('\n'.join(trace))
            g = golden.frames(golden.TWICE_AS_OFTEN * 4)
            report(1 not in g.device.asked, 'the golden model does that too: %d reports of endpoint 2, none of 1, and the '
                   'device was never asked for 1' % len(g.got))
            repaired = candidate()
            r = Case(repaired).run(cable) if repaired else None
            report(r and holds(r), 'with candidate.patch nothing else has to be assumed%s' % (r and ', %d states' % r['states']))
        old = Case(read(OLD)).run(cable)
        report(old['starved'][1, 'asked_in_turn'] and old['starved'][2, 'asked_in_turn'], 'the program before a4a4e3a forgets the question (FV-55)')
        report(old['starved'][1, 'other_forgotten'] and old['starved'][2, 'other_forgotten'],
               'the program before a4a4e3a is blocked by an endpoint that nobody asks for (FV-57)')
        forgets = golden.frames([(2, 1)] * 6, has=(1,), path=OLD)
        blocked = golden.frames([(2,)] + [(1,)] * 6, path=OLD)
        report(not forgets.got and not blocked.got, 'the golden model does both with that program: no report in 6 frames')
        report(4 * now['longest'] * STEPS <= PACKET, 'a step takes at most %d ticks, and two packets are at least %d such steps apart' % (
            now['longest'], STEPS))
        found = [j.result() for j in runs]
        wrong = [f[0] for f in found if f[0]]
        report(not wrong and sum(f[2] for f in found) and sum(f[3] for f in found),
               '%d random runs of the golden model are runs of the search: %d instructions, %d reports given, %d held%s'
               % (len(found), sum(f[1] for f in found), sum(f[2] for f in found), sum(f[3] for f in found),
                  '. ' + wrong[0] if wrong else ''))
        case = Case()
        rest = [a for a in now['not_reached'] if not case.labels['slot0'] <= a < case.labels['pass']]
        print('      %d of the %d instructions that can run did. The others: %s' % (
            len(case.code) - len(rest), len(case.code), case.places(rest)))
        if args.control:
            r = Case().run(cable, args.control, 'control', 3)
            print('      with requests on endpoint 0: %d states, %s, %s' % (
                r['states'], 'complete' if r['complete'] else 'not complete, so this is no proof',
                'no report lost or mixed up' if r['lost'] is None else r['lost'][-1].strip()))
    sys.exit(0 if good else 'this is not what the README says')


if __name__ == '__main__':
    main()
