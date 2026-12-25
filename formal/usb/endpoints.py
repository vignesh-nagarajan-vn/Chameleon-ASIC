"""The two report endpoints of the USB breakpoint program (programs/usb_break): does the
computer get the reports of one, whatever the other does?

    python3 formal/usb/endpoints.py            # one minute
    python3 formal/usb/endpoints.py --long     # with more requests on endpoint 0, needs 13 GB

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

import packets  # noqa: E402
import liveness  # noqa: E402
from chameleon import asm, isa  # noqa: E402

CURRENT = packets.PROGRAM
OLD = os.path.join(HERE, 'old', 'before_a4a4e3a.cham')
PATCH = os.path.join(HERE, 'candidate.patch')
KINDS = {'other_forgotten': 'the computer stops asking for the other endpoint',
         'asked_in_turn': 'the computer never asks twice for the other endpoint before it asks for this one',
         'no_errors': 'the computer asks as it likes, no packet is lost and nothing is held',
         'at_all': 'the computer asks as it likes'}
# What the computer sends on endpoint 0 besides, for cable.cpp.
NOTHING, READS, READS_AND_SETUP, READS_AND_OUT = 0, 1, 3, 5
NAMES = {NOTHING: 'nothing on endpoint 0', READS: 'IN on endpoint 0', READS_AND_SETUP: 'IN and SETUP on endpoint 0',
         READS_AND_OUT: 'IN and OUT on endpoint 0'}
# The shortest time from one packet to the next, in clocks, less the 5 ticks of a loop that
# looks for it: after the PID of an ACK its end of 3 bits, a gap of 2, then SYNC and PID.
PACKET = (3 + 2 + 16) * packets.BIT - 5 * 4
# Words of the state that only one engine uses: the up and the down engine.
PRIVATE = ((0x300, 0x305, 0x309, 0x30A), (0x301, 0x30B, 0x30C, 0x30D, 0x30E))
STEPS = 2                     # the same number in cable.cpp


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
        lines += ['%s %x' % (n, self.labels[n]) for n in ('slot0', 'pass', 'hit', 'send', 'sent')]
        lines += ['word %x %x' % w for w in sorted(words.items())]
        self.code = set()
        for p in (up, down):
            entry, end = p.config()['entry'], [p.base + len(p.words)]
            starts = [(entry, ())] + ([(self.labels['hit'], ())] if p is down else [])
            for (a, stack), names in self.dead(words, starts, end, PRIVATE[p is down]).items():
                first, second = (stack + (0, 0))[:2]
                registers = sum(liveness.BITS.get(n, 0) for n in names)
                lines.append(' '.join(['dead'] + ['%x' % v for v in (a, len(stack), first, second, registers)]
                                      + ['%x' % n for n in names if n not in liveness.BITS]))
                self.code.add(a)
        self.text = '\n'.join(lines) + '\n'

    @staticmethod
    def dead(words, starts, end, private):
        """{(address, return addresses): names of the registers, and of the words in `private`,
        that are not read again}. An address in a register never points to these words, which
        the search checks."""
        follow, effects, todo = {}, {}, list(starts)
        while todo:
            at = a, stack = todo.pop()
            if at in follow:
                continue
            assert a not in end and len(stack) <= 2
            d = isa.decode(words[a])
            reads, writes = liveness._effects(d, ())
            if d['name'] in ('ld', 'st') and not d['base'] and d['off'] in private:
                (reads if d['name'] == 'ld' else writes).add(d['off'])
            effects[at] = reads, writes
            jumps, always = d['name'] in ('jmp', 'call', 'ret'), d.get('cond') == 0
            on = [] if jumps and always else [(a + 1, stack)]
            if d['name'] == 'jmp':
                on.append((d['addr'], stack))
            elif d['name'] == 'call':
                on.append((d['addr'], stack + (a + 1,)))
            elif d['name'] == 'ret':
                on.append((stack[-1], stack[:-1]))
            follow[at] = on
            todo += on
        names = set(liveness.BITS) | set(private)
        live, changed = {at: set() for at in follow}, True
        while changed:
            changed = False
            for at, on in follow.items():
                now = (effects[at][0] & names) | (set().union(*(live[b] for b in on)) - effects[at][1])
                if now != live[at]:
                    live[at], changed = now, True
        return {at: names - live[at] for at in follow}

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

    def run(self, cable, control=NOTHING, limit=130_000_000, turns=True):
        """Returns {'states', 'complete', 'lost': trace, 'starved': {(endpoint, kind): trace or None}}.
        Without `turns` nothing is said about 'asked_in_turn', which saves memory."""
        r, trace = {'starved': {}, 'lost': None}, None
        for line in self._run(cable, limit, 'control', control, *[] if turns else ['any_turn']).splitlines():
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
    g = packets.anything(random.Random(seed), clocks)
    lines = g.recorded()
    given = sum(who == 'chip to computer' and text.startswith('DATA') for _, who, text in g.log)
    return Case().follow(cable, lines), len(lines), given, lines.count('host')


def holds(result, kinds=KINDS):
    return (result['complete'] and result['lost'] is None
            and not any(result['starved'].get((e, k)) for e in (1, 2) for k in kinds))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--long', action='store_true', help='SETUP and OUT as well, and 60 random runs of the golden model')
    args = ap.parse_args()
    good = True

    def report(ok, text):
        nonlocal good
        good = good and bool(ok)
        print(('ok    ' if ok else 'FAIL  ') + text, flush=True)
    current, repaired, before = Case(), candidate(), Case(read(OLD))
    with tempfile.TemporaryDirectory() as folder:
        cable = build(folder)
        reached = set()
        for control in (NOTHING, READS) + (READS_AND_SETUP, READS_AND_OUT) * args.long:
            now = current.run(cable, control)
            reached |= current.code - set(now['not_reached'])
            print('With %s, %d states:' % (NAMES[control], now['states']))
            report(now['complete'] and now['lost'] is None, 'no report is lost, and none is given as the other endpoint')
            for kind in ('other_forgotten', 'asked_in_turn'):
                report(holds(now, [kind]), 'an endpoint that is asked for again and again gets its reports if ' + KINDS[kind])
            trace = now['starved'][1, 'no_errors'] or now['starved'][1, 'at_all']
            if not trace:
                report(holds(now), 'an endpoint that is asked for again and again gets its reports. Nothing else is assumed')
                continue
            print('FAULT it does not if %s%s' % (KINDS['no_errors'], ':' if control == NOTHING else ', as above'))
            if control == NOTHING:
                print('\n'.join(trace))
                g = packets.frames(packets.TWICE_AS_OFTEN * 4)
                report(1 not in g.device.asked, 'the golden model does that too: %d reports of endpoint 2, none of 1, and '
                       'the device was never asked for 1' % len(g.got))
            r = Case(repaired).run(cable, control, turns=False) if repaired else None
            report(r and holds(r, ['other_forgotten', 'at_all']),
                   'with candidate.patch nothing else has to be assumed%s' % (r and ', %d states' % r['states']))
        old = before.run(cable)
        report(old['starved'][1, 'asked_in_turn'] and old['starved'][2, 'asked_in_turn'],
               'the program before a4a4e3a forgets the question (FV-55)')
        report(old['starved'][1, 'other_forgotten'] and old['starved'][2, 'other_forgotten'],
               'the program before a4a4e3a is blocked by an endpoint that nobody asks for (FV-57)')
        forgets = packets.frames([(2, 1)] * 6, has=(1,), path=OLD)
        blocked = packets.frames([(2,)] + [(1,)] * 6, path=OLD)
        report(not forgets.got and not blocked.got, 'the golden model does both with that program: no report in 6 frames')
        report(4 * now['longest'] * STEPS <= PACKET, 'a step takes at most %d ticks, and two packets are at least %d such '
               'steps apart' % (now['longest'], STEPS))
        with ProcessPoolExecutor() as pool:
            seeds = range(60 if args.long else 12)
            found = list(pool.map(compare, [cable] * len(seeds), seeds))
        wrong = [f[0] for f in found if f[0]]
        wrong += [w for w in (current.follow(cable, packets.hurry(silent).recorded()) for silent in (False, True)) if w]
        report(not wrong and sum(f[2] for f in found) and sum(f[3] for f in found),
               '%d random runs of the golden model are runs of the search: %d instructions, %d reports given, %d held%s'
               % (len(found), sum(f[1] for f in found), sum(f[2] for f in found), sum(f[3] for f in found),
                  '. ' + wrong[0] if wrong else ''))
        slots = range(current.labels['slot0'], current.labels['pass'])
        rest = sorted(current.code - reached - set(slots))
        print('      %d of the %d instructions that can run did. The others: %s' % (
            len(current.code) - len(rest), len(current.code), current.places(rest)))
    sys.exit(0 if good else 'this is not what the README says')


if __name__ == '__main__':
    main()
