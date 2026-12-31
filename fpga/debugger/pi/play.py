#!/usr/bin/env python3
"""Play the new recordings of ../again on the board, on its own Raspberry Pi, with the control
before and after. Needs Python's standard library and `chamhost` (fpga/acorn/host.c).

    play.py OUT             everything, with 20 + 20 planted errors. Appends to OUT/results.jsonl
    play.py summary OUT     what the files of OUT say, in a few lines

CHAMHOST is the host program, PACKS another folder with recordings. ONLY=REGEX takes some of the
recordings and CONTROLS=N plants N errors instead of 20: such a run is a rehearsal and does not count.

A run is one line `start`, one line for every planted error and every recording, and one line `end`.
A run that broke off has no `end`. Its lines stay, and the next start plays everything again,
because the board may have been loaded again in between. After an `end` nothing runs again, also if
the end is a difference or a planted error that the board missed. A results.jsonl that is published
next to the recordings counts too."""

import glob
import hashlib
import json
import lzma
import os
import random
import re
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ACORN = os.path.join(HERE, '..', '..', 'acorn')
sys.path.insert(0, ACORN)
from replay import LINE, pack, plant  # noqa: E402  the format and the control of the first runs

PACKS = os.environ.get('PACKS', os.path.join(HERE, '..', 'again'))
HOST = os.environ.get('CHAMHOST', os.path.join(ACORN, 'build', 'chamhost'))
RECORDINGS = 13


def recordings():
    """{name: entries}, only what its own bench passed. The files have to be the ones of SHA256SUMS."""
    for line in open(os.path.join(PACKS, 'SHA256SUMS')):
        want, name = line.split()
        with open(os.path.join(PACKS, name), 'rb') as f:
            if hashlib.sha256(f.read()).hexdigest() != want:
                sys.exit('%s is not the file of SHA256SUMS' % name)
    found = {}
    for path in sorted(glob.glob(os.path.join(PACKS, '*.xz'))):
        data, at = lzma.open(path).read(), 0
        judged = json.load(open(path[:-3] + '.json'))
        while at < len(data):
            size, = struct.unpack_from('<H', data, at)
            name = data[at + 2:at + 2 + size].decode()
            n, = struct.unpack_from('<I', data, at + 2 + size)
            at += 6 + size
            assert judged[name]['judge'] and judged[name]['entries'] == n, name
            found[name] = data[at:at + 9 * n]
            assert clocks(found[name]) == judged[name]['clocks'], name
            at += 9 * n
    return found


def clocks(entries):
    return sum(int.from_bytes(entries[j + 5:j + 9], 'little') >> 1 for j in range(0, len(entries), 9))


def play(name, entries, log):
    """One recording, in a process of its own. chamhost gives up by itself after 60 s and twice the
    time at 30 MHz. If it does not even do that, it is stopped here."""
    begin, text = time.time(), ''
    limit = float(os.environ.get('LIMIT', 0)) or 90 + clocks(entries) / 15e6
    try:
        run = subprocess.run([HOST, '-'], input=pack(name, entries), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=limit)
        text = run.stdout.decode(errors='replace')
    except subprocess.TimeoutExpired:
        text = '%s: no answer in %.0f s\n' % (name, limit)
    except OSError as e:
        text = '%s: %s\n' % (name, e)
    log.write(text)
    log.flush()
    for said, *numbers, seconds in LINE.findall(text):
        if said == name:
            ran, wrong, first, want, got, _, stalls = numbers
            row = dict(clocks=int(ran), wrong=int(wrong), stalls=int(stalls), seconds=float(seconds))
            return dict(row, first=int(first), want=want, got=got) if row['wrong'] else row
    return dict(clocks=0, wrong=None, seconds=round(time.time() - begin, 2), said=text.strip()[-200:])


def commit():
    run = subprocess.run(['git', '-C', HERE, 'rev-parse', 'HEAD'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    return run.stdout.strip()


def lines(out):
    path = os.path.join(out, 'results.jsonl')
    return [json.loads(line) for line in open(path)] if os.path.exists(path) else []


def main(out):
    before = lines(out)
    over = [r for r in before + lines(PACKS) if r['kind'] == 'end' and r['whole']]
    if over:
        print('The replay is done already: %s' % over[0]['text'])
        return not over[0]['pass']
    every = recordings()
    only, planted = os.environ.get('ONLY', ''), int(os.environ.get('CONTROLS', 20))
    chosen = {n: e for n, e in every.items() if re.search(only, n)}
    whole = len(chosen) == RECORDINGS and planted == 20
    run = 1 + sum(r['kind'] == 'start' for r in before)
    with open(os.path.join(out, 'results.jsonl'), 'a') as f, open(os.path.join(out, 'chamhost.txt'), 'a') as log:
        def say(kind, **row):
            f.write(json.dumps(dict(kind=kind, run=run, **row)) + '\n')
            f.flush()
            return row

        def control(when):
            # Every recording gets an error, and the rest of the 20 are drawn. The places are the same on every board.
            r, found = random.Random('again ' + when), 0
            names = sorted(chosen)
            picked = (r.sample(names, len(names)) + r.choices(names, k=max(0, planted - len(names))))[:planted]
            for name in picked:
                changed, clock, length, bit = plant(chosen[name], r)
                row = play(name, changed, log)
                good = (row.get('first') == clock and row['wrong'] == length and int(row['want'], 16) ^ int(row['got'], 16) == 1 << bit)
                found += say('control', when=when, name=name, clock=clock, length=length, bit=bit, found=good, board=row)['found']
            print('%s: %d of %d planted errors reported at their clock' % (when, found, len(picked)), flush=True)
            return found == len(picked)

        say('start', utc=time.strftime('%FT%TZ', time.gmtime()), host=os.uname().nodename, commit=commit(),
            bitstream=os.environ.get('BITSTREAM', ''), recordings=len(chosen), whole=whole)
        good, rows = control('before'), {}
        for name, entries in sorted(chosen.items(), key=lambda item: clocks(item[1])):
            row = play(name, entries, log)
            row['pass'] = row['wrong'] == 0 and row['clocks'] == clocks(entries)
            rows[name] = say('recording', name=name, expected=clocks(entries), **row)
        good = control('after') and good
        bad = [n for n, row in rows.items() if not row['pass']]
        for name in bad[:5]:            # to see whether it comes again. Changes nothing in the result
            for _ in range(2):
                say('extra', name=name, **play(name, chosen[name], log))
        text = '%d of %d recordings without a difference, %d clocks compared' % (
            len(rows) - len(bad), len(rows), sum(row['clocks'] for row in rows.values()))
        text += '' if good else '. A planted error was missed, so this replay does not count'
        text += '' if whole else ' (a rehearsal)'
        say('end', utc=time.strftime('%FT%TZ', time.gmtime()), whole=whole, counts=whole and good, **{'pass': good and not bad}, text=text)
    print(text)
    for name in bad:
        print('NOT %s: %s' % (name, {k: v for k, v in rows[name].items() if k in ('wrong', 'first', 'want', 'got', 'said')}))
    return bool(bad) or not good


def summary(out):
    """The live tests, as far as their files say."""
    def rows(name):
        path = os.path.join(out, 'live', name)
        text = open(path, errors='replace').read() if os.path.exists(path) else ''
        return text, [json.loads(x) for x in text.splitlines() if x.startswith('{') and x.endswith('}')]
    a, _ = rows('a.txt')
    _, b = rows('b.jsonl')
    _, c = rows('c.jsonl')
    if a or b or c:
        print('A: %s' % (re.findall(r'\d+ of 14 passed', a) or ['not finished'])[-1])
        print('B: %d of 30 passed, %d have a result' % (sum(r['result'] == 'pass' for r in b), len(b)))
        print('C: %d of 200 programs. Of %d bytes: process %d, line %d, whole stack %d' % (
            len(c), *(sum(r[k] for r in c) for k in ('bytes', 'pid', 'line', 'stack'))))
    found = [r for r in lines(out) if r['kind'] == 'recording' and not r['pass']]
    print('Replay: %s' % ([r['text'] for r in lines(out) if r['kind'] == 'end'] or ['no result'])[-1])
    if found:
        print('Recordings that did not pass, in all starts: %s' % ', '.join(sorted({r['name'] for r in found})))


if __name__ == '__main__':
    if sys.argv[1:2] == ['summary'] and len(sys.argv) == 3:
        sys.exit(summary(sys.argv[2]))
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
