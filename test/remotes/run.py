#!/usr/bin/env python3
"""Recordings of real infrared remote controls, played into the simulated chip. RULE.md was pushed before the run.

    python3 test/remotes/run.py                  # the scored run: writes results.json, then README.md
    python3 test/remotes/run.py --page           # README.md again from results.json
    python3 test/remotes/run.py --causes         # reads the signals behind results.json again, writes causes.json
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

RESULTS, CAUSES, PAGE = (os.path.join(HERE, n) for n in ('results.json', 'causes.json', 'README.md'))
PAUSE = 2300, 15000          # us: a space of this length inside an RC-5 frame is none of RC-5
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
             '| Files with a right recording in which every other one is right too, or nothing for both | %d |' % len(clean),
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
    with open(CAUSES, encoding='utf-8') as f:
        pause = json.load(f)
    rest, nec, alone = len(every) - ours - count['left out'], by['NEC'], count['chip alone']
    share = lambda n, of: '%.1f %%' % (100 * n / of) if of else 'none'
    lines += ['', '**Next to the prediction**', '', '| What | Predicted | Came |', '|---|---|---|',
              '| Recordings that count | 250 to 400 | %d |' % ours,
              '| right | 85 to 97 %% | %s |' % share(count['right'], ours),
              '| wrong | at most 2 %% | %s |' % share(count['wrong'], ours),
              '| ghost | at most 3 %% | %s |' % share(count['ghost'], ours),
              '| NEC right | more than 97 %% | %s |' % share(nec['right'], sum(nec[v] for v in counts)),
              '| RC5 among the silent ones | most | %d of %d |' % (by['RC5']['silent'], count['silent']),
              '| The chip alone, of the recordings that do not count | 1 to 6 %% | %s |' % share(alone, rest),
              '| SIRCS, by IRMP | none | %d |' % sum(by['SIRCS'].values()),
              '| The same at real speed | 10 of 10 | %d of %d |' % (sum(r['same'] for r in result['real_speed']), len(result['real_speed']))]
    odd = {}
    for p, r in every:
        if r['verdict'] not in ('right', 'neither'):
            odd.setdefault((p, r['verdict']), []).append(r)
    lines += ['', '**Every file with another verdict.** Each recording is in [results.json](results.json).', '',
              '| File | Verdict | Recordings | IRMP | The chip |', '|---|---|---|---|---|']
    kinds = lambda rs, key: ', '.join(sorted({m[0] for r in rs for m in r.get(key, ())})) or 'nothing'
    for (p, verdict), rs in sorted(odd.items(), key=lambda x: (x[0][1], -len(x[1]), x[0][0])):
        lines.append('| %s | %s | %d | %s | %s |' % (p, verdict, len(rs), kinds(rs, 'irmp'), kinds(rs, 'got')))
    lines += ['', 'Of the %d silent recordings that IRMP calls RC5, %d have a space of %g to %g ms inside the frame. Of the %d right ones, %d have one.' % (
        *pause['silent'], PAUSE[0] / 1e3, PAUSE[1] / 1e3, *pause['right'])]
    others = collections.Counter(x for _, r in every for x in {m[0] for m in r.get('irmp', ()) if m[0] not in RECEIVER})
    lines += ['', 'What IRMP takes the others for, with the number of recordings. It can take one recording for several, and many of these are guesses: '
              + ', '.join('%s %d' % x for x in sorted(others.items(), key=lambda x: (-x[1], x[0]))) + '. In %d recordings it reads nothing at all.' % sum(not r.get('irmp') and r['verdict'] != 'left out' for _, r in every)]
    return '\n'.join(lines) + '\n'


def causes():
    """How many of the recordings that IRMP calls RC5 have a pause inside the frame: [all, with a pause]."""
    with open(RESULTS, encoding='utf-8') as f:
        files = json.load(f)['files']
    out = {'silent': [0, 0], 'right': [0, 0]}
    for path, f in files.items():
        us = {n: times for n, _, times in captures.raws(path)}
        for r in f['captures']:
            if any(m[0] == 'RC5' for m in r.get('want', ())):
                out[r['verdict']][0] += 1
                out[r['verdict']][1] += any(PAUSE[0] < t < PAUSE[1] for t in us[r['n']][1:-1:2])
    with open(CAUSES, 'w', encoding='utf-8') as f:
        f.write(json.dumps(out) + '\n')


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
    ap.add_argument('--causes', action='store_true')
    ap.add_argument('--try', type=int, dest='some', metavar='N')
    ap.add_argument('--seed', type=int, default=1, help='for --try')
    a = ap.parse_args()
    if a.page or a.check:
        return page(a.check)
    captures.fetch()
    if a.causes:
        causes()
        return page(False)
    if a.some:
        count, rest = collections.Counter(), captures.order(captures.every())[captures.DRAWN:]
        for path, r in rows(rest, keep=lambda jobs: random.Random(a.seed).sample(jobs, a.some)):
            count[r['verdict']] += 1
            if r['verdict'] not in ('right', 'neither'):
                print(path, r['name'], r['verdict'], r.get('why') or '', 'IRMP', text(r.get('want', ())), [x[0] for x in r.get('irmp', ())], 'chip', text(r.get('got', ())), flush=True)
        print(dict(count))
        return
    scored()
    causes()
    page(False)


if __name__ == '__main__':
    main()
