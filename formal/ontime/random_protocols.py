"""The timing answer for the programs that the compiler made for the 1,000 random protocols (docs/random-protocols).

    python3 formal/ontime/random_protocols.py            # all, writes random_results.json
    python3 formal/ontime/random_protocols.py --first 20 # some, prints only

No new round and no new protocol: the sheets are those of the saved number. Each protocol has a sender and a
receiver. Each is followed like a program of the library, and the separate checker judges its certificate.
"""

import argparse
import collections
import json
import multiprocessing
import os
import time

import checker
import explorer
import library
from chameleon.protogen import compiler, draw
from timing import Timing

KEY = json.load(open(os.path.join(library.ROOT, 'docs', 'random-protocols', 'beacon.json')))['randomness']
GOOD = 'the host can be late between frames only'
LANES = [{'pad': 'uo0', 'src': None, 'oe': None, 'od': False}]


def settings(build, engine):
    """The engine's settings as the compiler writes them for the host."""
    from chameleon import model
    m = model.Model()
    base = 0x1000 + 0x40 * engine
    for a, words in build.writes:
        if a == base:
            for n, w in enumerate(words):
                m.write_cfg_word(0, n, w)
    return {k: int(getattr(m.engines[0].cfg, k)) for k in model.EngineConfig().__dict__ if k in checker.CONFIG}


def one(index):
    sheet, _ = draw.draw(KEY, index)
    try:
        b = compiler.build(sheet)
    except compiler.DoesNotFit as e:
        return index, {'refused': str(e).split(':')[0]}
    res = {}
    ldiv = next(w[0] for a, w in b.writes if a == 0x1200)
    for engine, name in enumerate(('sender', 'receiver')):
        t = time.time()
        try:
            # The host and the other engine write to the data behind the code, so none of it is taken as known.
            cert, ex, _ = explorer.certificate('random %d %s' % (index, name), list(b.words), 0, settings(b, engine), LANES, [0] * 8,
                                               shared=set(range(b.code, len(b.words))))
        except (explorer.Open, MemoryError) as e:
            res[name] = {'open': str(e) or 'no memory left'}
            continue
        try:
            checker.check(json.loads(json.dumps(cert)))
            ok = 'accept'
        except checker.Reject as e:
            ok = str(e)
        tm = Timing(cert)
        spare = queued(tm, *inside(cert, tm), ldiv)
        waits = [(w['who'], w['how'], tm.text(a)) for a, w in tm.waits.items() if 'host' in w['who']]
        res[name] = {'states': len(cert['states']), 'checker': ok, 'forgotten': len(ex.widened), 'host': waits,
                     'deadline': min((d['clocks'] for d in tm.deadlines()), default=None),
                     'lane_spare': spare, 'seconds': round(time.time() - t, 1)}
    return index, res


def inside(cert, tm):
    """Pairs of places that feed the lane with no wait for the host between them: the way stays inside a frame. Then the
    places that feed it first, behind the start or behind a wait for the host."""
    feed = {r[i] for r in cert['times']['lane'] for i in (0, 1)}
    host = {a for a, w in tm.waits.items() if 'host' in w['who'] and w['how'] == 'stalls'}
    pc = [s[0] for s in cert['states']]
    pairs, first = set(), set()
    for p in feed | host | {'start'}:
        begin = [0] if p == 'start' else [j for i, a in enumerate(pc) if a == p for j in cert['next'][i]]
        seen, todo = set(), list(begin)
        while todo:
            i = todo.pop()
            if i in seen or pc[i] in host:
                continue
            seen.add(i)
            if pc[i] not in feed:
                todo += cert['next'][i]
            elif p in feed:
                pairs.add((p, pc[i]))
            else:
                first.add(pc[i])
    return pairs, first


def queued(tm, frame, first, ldiv):
    """The least number of clocks for which the lane still has bits when the program brings the next ones, or None if it is
    not known. The queue holds 32 bits, and a bit takes LDIV/256 clocks or more. Negative: the lane can run empty."""
    rows = [r for r in tm.lanes({}) if (r['from'], r['to']) in frame]
    if not rows or any(not r['bits'] or r['ticks'] is None for r in rows):
        return None
    # Before the first bits of a frame the queue is empty. Every other place starts at a full queue, and the least over
    # all ways to it is taken until nothing changes. Everything is in 1/256 clock.
    full = 32 * ldiv
    left = {a: 0 if a in first else full for r in rows for a in (r['from'], r['to'])}
    worst, change = full, True
    while change:
        change = False
        for r in rows:
            least = min(left[r['from']] + r['bits'] * ldiv, full) - 256 * tm.most(r['ticks'])
            worst = min(worst, least)
            if max(least, 0) < left[r['to']]:
                left[r['to']], change = max(least, 0), True
    return worst // 256 if first else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--first', type=int, default=1000)
    ap.add_argument('--jobs', type=int)
    a = ap.parse_args()
    with multiprocessing.Pool(a.jobs) as pool:
        rows = {}
        for i, r in pool.imap_unordered(one, range(a.first)):
            rows[i] = r
            kind = next(iter(count({i: r})))
            if len(rows) % 50 == 0 or kind not in (GOOD, 'refused by the compiler'):
                print(len(rows), 'done,', i, kind, json.dumps(r) if kind == 'other' else '', flush=True)
    for r in rows.values():
        for x in ('sender', 'receiver'):
            r.get(x, {}).pop('seconds', None)
    print(json.dumps(count(rows), indent=1))
    if a.first < 1000:
        for i in sorted(rows):
            print(i, json.dumps(rows[i]))
    else:
        library.write('random_results.json', {'count': count(rows), 'rows': {str(i): rows[i] for i in sorted(rows)}})


def good(r):
    """Both programs followed and accepted, one place of the sender waits for the host, no edge behind any other one
    waits for it, and the lane has bits until the end of each frame."""
    s, e = r['sender'], r['receiver']
    stands = [w for w in s.get('host', []) + e.get('host', []) if w[1] == 'stalls']
    return s.get('checker') == e.get('checker') == 'accept' and len(stands) == 1 and s['lane_spare'] is not None and s['lane_spare'] >= 0


def count(rows):
    c = collections.Counter()
    for r in rows.values():
        if 'refused' in r:
            c['refused by the compiler'] += 1
        elif 'open' in r['sender'] or 'open' in r['receiver']:
            c['open'] += 1
        else:
            c[GOOD if good(r) else 'other'] += 1
    return dict(c)


if __name__ == '__main__':
    main()
