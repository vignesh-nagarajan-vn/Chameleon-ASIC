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
            row = dict(row, error='no run found') if r is None else \
                measure.Case(cert, tm, witness.scenario(r[0], r[3]), d, r[2]).measure()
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
        want = library.read('model_results.json')
        for k in res:
            if res[k] != want.get(k):
                sys.exit('model_results.json differs for ' + k)
    else:
        library.write('model_results.json', res)


if __name__ == '__main__':
    main()
