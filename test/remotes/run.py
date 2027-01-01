#!/usr/bin/env python3
"""Recordings of real infrared remote controls, played into the simulated chip. RULE.md was pushed before the run.

    python3 test/remotes/run.py                  # the scored run: writes results.json, then README.md
    python3 test/remotes/run.py --page           # README.md again from results.json
    python3 test/remotes/run.py --check          # fails if README.md is not what results.json gives
    python3 test/remotes/run.py --try 50         # captures of files that are NOT drawn, writes nothing

Needs git, a C compiler and Verilator, and the network once. JOBS sets the number of processes (2)."""

import argparse
import collections
import hashlib
import json
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import captures  # noqa: E402
import listen  # noqa: E402
from score import RECEIVER, score  # noqa: E402

RESULTS, PAGE = os.path.join(HERE, 'results.json'), os.path.join(HERE, 'README.md')
REAL = 10           # in so many files the first right one is played again at its real speed
START, END = '<!-- results -->\n', '<!-- end -->'


def one(job):
    path, n, name, us, speed = job
    row = {'n': n, 'name': name, 'edges': len(us)}
    if not captures.usable(us):
        return dict(row, verdict='left out', why='a time of 0, or no times')
    line = captures.edges(us)
    irmp = captures.irmp(line)
    if irmp and irmp[0][0].startswith('no answer'):
        return dict(row, verdict='left out', why=irmp[0][0])
    chip = listen.chip(line, speed)
    verdict, want, got = score(irmp, chip)
    return dict(row, verdict=verdict, irmp=irmp, chip=chip, want=want, got=got)


def rows(paths, speed=listen.SPEED, keep=None):
    jobs = [(p, n, name, us, speed) for p in paths for n, name, us in captures.raws(p)]
    if keep:
        jobs = [j for j in jobs if (j[0], j[1]) in keep] if not callable(keep) else keep(jobs)
    with ProcessPoolExecutor(int(os.environ.get('JOBS', 2))) as pool:
        for k, (job, row) in enumerate(zip(jobs, pool.map(one, jobs))):
            if k % 50 == 49:
                print('%d of %d' % (k + 1, len(jobs)), file=sys.stderr, flush=True)
            yield job[0], row


def scored():
    paths = captures.every()
    drawn = captures.order(paths)[:captures.DRAWN]
    files = {p: {'sha256': hashlib.sha256(captures.read(p)).hexdigest(), 'captures': []} for p in drawn}
    for path, row in rows(drawn):
        files[path]['captures'].append(row)
    right = [next(((p, r['n']) for r in files[p]['captures'] if r['verdict'] == 'right'), None) for p in drawn]
    right = [x for x in right if x][:REAL]
    plain = {(p, r['n']): json.dumps(r) for p in drawn for r in files[p]['captures']}
    again = [{'file': p, 'n': r['n'], 'same': json.dumps(r) == plain[p, r['n']]} for p, r in rows(drawn, 1, set(right))] if right else []
    result = {'commit': captures.COMMIT, 'files_with_raw': len(paths), 'speed': listen.SPEED, 'files': files, 'real_speed': again}
    with open(RESULTS, 'w', encoding='utf-8') as f:
        f.write(pretty(result))


def pretty(result):
    """One line for each capture, so that a change can be read."""
    head = {k: v for k, v in result.items() if k != 'files'}
    files = ',\n'.join('  %s: {"sha256": "%s", "captures": [\n%s]}' % (
        json.dumps(p), f['sha256'], ',\n'.join('   ' + json.dumps(r) for r in f['captures'])) for p, f in result['files'].items())
    return json.dumps(head)[:-1] + ',\n "files": {\n' + files + '}}\n'


def text(messages):
    return ', '.join('%s %04X %02X' % tuple(m) for m in messages) or 'nothing'


def table():
    with open(RESULTS, encoding='utf-8') as f:
        result = json.load(f)
    every = [(p, r) for p, f in result['files'].items() for r in f['captures']]
    count = collections.Counter(r['verdict'] for _, r in every)
    counts = 'right', 'ghost', 'wrong', 'silent'
    ours = sum(count[v] for v in counts)
    of = lambda *v: {p for p, r in every if r['verdict'] in v}
    clean = of('right') - of('ghost', 'wrong', 'silent', 'chip alone')
    lines = ['| What | Number |', '|---|---|',
             '| Files drawn, of the %d with a raw recording outside `_Converted_` | %d |' % (result['files_with_raw'], len(result['files'])),
             '| Recordings in them, one for each button | %d |' % len(every),
             '| IRMP reads a message of a protocol that I have a receiver for | %d, in %d files |' % (ours, len(of(*counts))),
             '| of these **right**: the chip reads the same messages, and no receiver reads another | **%d of %d** |' % (count['right'], ours),
             '| of these **ghost**: the receiver of that protocol is right, and another one reads a message that is not there | %d |' % count['ghost'],
             '| of these **wrong**: the receiver of that protocol reads a message that IRMP does not | %d |' % count['wrong'],
             '| of these **silent**: the chip misses a message and reads none that is wrong | %d |' % count['silent'],
             '| IRMP reads no such message, and neither does the chip | %d |' % count['neither'],
             '| IRMP reads no such message, but the chip does | %d |' % count['chip alone'],
             '| Left out | %d |' % count['left out'],
             '| Files with a right recording and no other one that is a ghost, wrong, silent or read by the chip alone | %d |' % len(clean),
             '| Right ones of different files, played again at their real speed with the same result | %d of %d |' % (sum(r['same'] for r in result['real_speed']), len(result['real_speed'])), '']
    by = {k: collections.Counter() for k in RECEIVER}
    for _, r in every:
        for name in {m[0] for m in r.get('want', ())}:
            by[name][r['verdict']] += 1
    lines += ['| Protocol, as IRMP names it | Receiver | Recordings | Right | Ghost | Wrong | Silent |', '|---|---|---|---|---|---|---|']
    for name, where in RECEIVER.items():
        c = by[name]
        lines.append('| %s | [%s](../../programs/%s/README.md) | %d | %s |' % (
            name, where, where, sum(c[v] for v in counts), ' | '.join(str(c[v]) for v in counts)))
    odd = [(p, r) for p, r in every if r['verdict'] in ('wrong', 'silent', 'ghost', 'chip alone', 'left out')]
    lines += ['', 'Every recording that is not right, and not one for which both read nothing:' if odd else 'There is no other case.', '']
    if odd:
        lines += ['| File | Button | Verdict | IRMP | The chip |', '|---|---|---|---|---|']
        for p, r in odd:
            others = sorted({x[0] for x in r.get('irmp', ()) if x[0] not in RECEIVER})
            lines.append('| %s | %s | %s | %s | %s |' % (p.replace('|', ' '), r['name'].replace('|', ' '), r['verdict'],
                                                       r.get('why') or text(r['want']) + (' (and ' + ', '.join(others) + ')' if others else ''), text(r.get('got', ()))))
    others = collections.Counter(x for _, r in every for x in {m[0] for m in r.get('irmp', ()) if m[0] not in RECEIVER})
    lines += ['', 'What IRMP takes the others for, with the number of recordings. It can take one recording for several, and it is often a guess: '
              + ', '.join('%s %d' % x for x in sorted(others.items(), key=lambda x: (-x[1], x[0]))) + '. In %d recordings it reads nothing at all.' % sum(not r.get('irmp') and r['verdict'] != 'left out' for _, r in every)]
    return '\n'.join(lines) + '\n'


def page(check):
    with open(PAGE, encoding='utf-8') as f:
        old = f.read()
    new = old[:old.index(START) + len(START)] + table() + old[old.index(END):]
    if check:
        if new != old:
            sys.exit('test/remotes/README.md is stale: python3 test/remotes/run.py --page')
        return
    with open(PAGE, 'w', encoding='utf-8') as f:
        f.write(new)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--page', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--try', type=int, dest='some', metavar='N')
    ap.add_argument('--seed', type=int, default=1, help='for --try')
    a = ap.parse_args()
    if a.page or a.check:
        return page(a.check)
    captures.fetch()
    if a.some:
        count, rest = collections.Counter(), captures.order(captures.every())[captures.DRAWN:]
        for path, r in rows(rest, keep=lambda jobs: random.Random(a.seed).sample(jobs, a.some)):
            count[r['verdict']] += 1
            if r['verdict'] not in ('right', 'neither'):
                print(path, r['name'], r['verdict'], r.get('why') or '', 'IRMP', text(r.get('want', ())), [x[0] for x in r.get('irmp', ())], 'chip', text(r.get('got', ())), flush=True)
        print(dict(count))
        return
    scored()
    page(False)


if __name__ == '__main__':
    main()
