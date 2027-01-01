"""Measures every predicted deadline and answer time on the golden model (rules.md section 5).

    python3 formal/ontime/scenarios.py            # all programs, writes model_results.json
    python3 formal/ontime/scenarios.py --short    # a fixed part of them for CI, compared with model_results.json
    python3 formal/ontime/scenarios.py --only can # programs whose name holds this text, prints only
"""

import argparse
import hashlib
import json
import multiprocessing
import os
import sys
import traceback

import library
import measure
import witness
from predict import timing_of


def variants(sc):
    """The run that was found, then the same with other bits in one host word, the last word first."""
    yield sc
    for n in reversed(range(len(sc['words']))):
        w = sc['words'][n]
        if w is not None:
            others = [w ^ 1 << k for k in range(32)] + [w & (1 << k) - 1 for k in range(32)] + [w >> k << k for k in range(1, 32)]
            for v in dict.fromkeys(others):
                if v != w:
                    yield dict(sc, words=sc['words'][:n] + [v] + sc['words'][n + 1:])


def one(job):
    key, setup, shared, part = job
    try:
        cert, ex, g = library.explore(key, setup, shared)
    except library.explorer.Open as e:
        return key, part, {'open': str(e)}
    tm = timing_of(key, setup, cert)
    f = witness.Finder(ex, g)
    f.polls = cert['polls']
    out = {'deadlines': [], 'answers': []}
    for n, d in enumerate(tm.deadlines()):
        if n % part[1] != part[0]:
            continue
        row = {'table': d['table'], 'from': d['from'], 'to': d['to']}
        try:
            r = f.deadline(d['table'], d['from'], d['to'])
            if r is None:
                row['error'] = 'no run found'
            for sc in variants(witness.scenario(r[0], r[3])) if r else ():
                # Data bits that the way leaves free. Whether an edge follows can depend on them.
                case = measure.Case(cert, tm, sc, d, r[2])
                if 'right' in row and not case.phase()[0]:
                    continue                            # other data, another way
                new = case.measure()
                row = dict(new, right=right(d, new))
                if row['right'] != 'wrong':
                    break
        except Exception:
            row['error'] = traceback.format_exc(limit=-3)
        row['right'] = right(d, row)
        out['deadlines'].append(row)
    for n, a in enumerate(tm.answers()):
        if n % part[1] != part[0]:
            continue
        row = {'wait': a['wait'], 'edge': a['edge']}
        try:
            r = f.answer(a['wait'], a['edge'])
            row = dict(row, error='no run found') if r is None else \
                measure.answer(cert, tm, witness.scenario(r[0], r[3]), a, r[2])
        except Exception:
            row['error'] = traceback.format_exc(limit=-3)
        out['answers'].append(row)
    return key, part, out


def right(d, row):
    """'right', 'later' (holds, but the shortest way was not found), 'wrong' or 'not measured'."""
    if 'error' in row:
        return 'not measured'
    ok = all(row['on_time']) and measure.expected(d['late'], row['late'])
    if not ok:
        return 'wrong'
    want = 4 * (d['ticks'] * row['div'] // 256) - 1
    if row['shortest'] and row['measured'] == want:
        return 'right'
    return 'later' if row['measured'] > want else 'wrong'


def jobs(only, short):
    chosen, found = library.read('chosen.json'), library.read('library.json')
    res = []
    for key in sorted(chosen):
        if only not in key or 'open' in found.get(key, {'open': 1}):
            continue
        if short and int(hashlib.sha256(key.encode()).hexdigest(), 16) % 8:
            continue
        parts = 1 if short or found[key]['states'] > 3000 else 4
        res += [(key, chosen[key], found[key]['shared'], (p, parts)) for p in range(parts)]
    # The long ones first.
    return sorted(res, key=lambda j: -found[j[0]]['states'])


def run(todo, workers=None):
    found = {}
    with multiprocessing.Pool(workers) as pool:
        for key, part, r in pool.imap_unordered(one, todo, chunksize=1):
            found.setdefault(key, []).append((part, r))
            print(key, part, count({key: r}), flush=True)
    res = {}
    for key, rows in sorted(found.items()):
        rows.sort(key=lambda r: r[0])
        if 'open' in rows[0][1]:
            res[key] = rows[0][1]
            continue
        res[key] = {k: sorted((x for _, r in rows for x in r[k]), key=lambda x: [str(x.get(y)) for y in ('table', 'from', 'to', 'wait', 'edge')])
                    for k in ('deadlines', 'answers')}
    return res


def count(res):
    c = {}
    for r in res.values():
        for d in r.get('deadlines', []):
            c[d['right']] = c.get(d['right'], 0) + 1
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--short', action='store_true')
    ap.add_argument('--only', default='')
    ap.add_argument('--jobs', type=int)
    a = ap.parse_args()
    res = run(jobs(a.only, a.short), a.jobs)
    print(count(res))
    if a.only:
        for k, r in res.items():
            for d in r.get('deadlines', []) + r.get('answers', []):
                print(k, json.dumps(d))
    elif a.short:
        # The search for a run has a time limit, so a slow machine can find fewer runs. What was right has to be right again.
        want = library.read('model_results.json')
        name = lambda d: (d['table'], d['from'], d['to'])
        for k, r in res.items():
            old = {name(d): d['right'] for d in want[k]['deadlines']}
            for d in r['deadlines']:
                if d['right'] == 'wrong' or old[name(d)] == 'right' and d['right'] != 'right':
                    sys.exit('%s: %s is %s now' % (k, name(d), d['right']))
            for x in r['answers']:
                if x.get('seen') and not x['least'] <= x['seen'][0] <= x['seen'][1] <= x['most']:
                    sys.exit('%s: an answer time is out of its range: %s' % (k, x))
    else:
        library.write('model_results.json', res)


if __name__ == '__main__':
    main()
