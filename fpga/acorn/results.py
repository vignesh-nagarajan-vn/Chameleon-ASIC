"""Writes the results of README.md from what the boards said (results/).

    results.py            write the tables
    results.py --check    fail if the page is stale

results/replay/BOARD.json     what replay.py found, one file for each board: [clocks, clocks that differ,
                              times the memory was late], and the first difference if there is one
results/live/RUN/BOARD.jsonl  what pi/drivers.py and pi/debug.py printed, one line for each test
results/live/RUN/shared.txt   there if somebody else used a board during that run
results/lines/BOARD.jsonl     what pi/who.py printed, one line for each program
results/lines-2/BOARD.jsonl   the same for the second run, with a register position for each device
results/others/BOARD.jsonl    what pi/sealed.py printed, one line for each test
results/card/BOARD.jsonl      what pi/flash.py printed, one line for each speed
No number is typed here."""
import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
PAGE = os.path.join(HERE, 'README.md')
BEGIN, END = '<!-- results -->', '<!-- end of results -->'
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import chip_modules  # noqa: E402

GROUPS = ('Sealed', 'Draw', 'Base', 'Random', 'Recordings')


def lists():
    makefile = open(os.path.join(ROOT, 'test', 'Makefile'), encoding='utf-8').read()
    return dict(Sealed=chip_modules.blind(makefile), Draw=chip_modules.draw(makefile), Base=chip_modules.base(makefile))


def group(name, modules):
    kind, rest = name.split('-', 1)
    if kind == 'random':
        return 'Random'
    if kind == 'recording':
        return 'Recordings'
    return next(g for g, names in modules.items() if rest in names)


def read(*path):
    return {re.sub(r'\..*', '', os.path.basename(p)): p for p in sorted(glob.glob(os.path.join(HERE, 'results', *path)))}


def rows(path):
    return [json.loads(line) for line in open(path, encoding='utf-8')]


def totals():
    """For scripts/evidence.py too."""
    replay = {b: json.load(open(p)) for b, p in read('replay', '*.json').items()}
    modules, on = lists(), collections.defaultdict(lambda: collections.defaultdict(dict))
    for b, part in replay.items():
        assert all(c[3] for c in part['control']), '%s missed a planted error, so its replay does not count' % b
        for name, row in part['rows'].items():
            on[group(name, modules)][name][b] = row
    every = [row for g in on.values() for name in g.values() for row in name.values()]
    # One long file is in two parts (name, name-1), and one is there again with repaired pulses (straight)
    names = on['Recordings']
    device = {n for n in names if not n.endswith('_straight') and not (n.endswith('-1') and n[:-2] in names)}
    runs = {k: {b: rows(p) for b, p in read('live', k, '*.jsonl').items()} for k in sorted(os.listdir(os.path.join(HERE, 'results', 'live')))}
    alone = max((k for k in runs if not read('live', k, 'shared.txt')), key=int)
    lines = {run: {b: rows(p) for b, p in read(run, '*.jsonl').items()} for run in ('lines', 'lines-2')}
    others = {b: rows(p) for b, p in read('others', '*.jsonl').items()}
    card = {b: rows(p) for b, p in read('card', '*.jsonl').items()}
    return dict(
        all={g: len(on[g]) for g in GROUPS}, good={g: sum(all(r[1] == 0 for r in by.values()) for by in on[g].values()) for g in GROUPS},
        by={b: {g: sum(b in by for by in on[g].values()) for g in GROUPS} for b in replay},
        devices=len(device), clocks=sum(r[0] for r in every), wrong=sum(r[1] for r in every), played=len(every),
        control=sum(len(p['control']) for p in replay.values()), live=runs, alone=alone, lines=lines, others=others, card=card)


def render():
    t = totals()
    boards = sorted(set(t['by']) | {b for run in t['live'].values() for b in run})
    lines = ['**Linux and GDB**, run %s of %d, the last one in which nobody else used a board, at 60 MHz:' % (t['alone'], len(t['live'])), '',
             '| Test | ' + ' | '.join(boards) + ' |', '| --- |' + ' --- |' * len(boards)]
    now = t['live'][t['alone']]
    for test in dict.fromkeys(r['test'] for by in now.values() for r in by):
        said = [next((r['result'] for r in now.get(b, []) if r['test'] == test), 'not run') for b in boards]
        lines.append('| %s | %s |' % (test, ' | '.join(w if w in ('pass', 'not run') else '**fail**' for w in said)))
    lines += ['', 'All runs, with the tests that failed:', '', '| Run | Passed | Failed |', '| --- | --- | --- |']
    for k, by in t['live'].items():
        every = [(b, r) for b in by for r in by[b]]
        bad = ['%s on %s' % (r['test'], b) for b, r in every if r['result'] != 'pass']
        note = ' (somebody else used it too, [below](#what-went-wrong-on-the-way))' if read('live', k, 'shared.txt') else ''
        lines.append('| %s | %d of %d on %d boards | %s%s |' % (k, len(every) - len(bad), len(every), len(by), ', '.join(bad) or 'none', note))
    lines += ['', '**Replay.** Every clock of a recording is compared, on all 24 output bits:', '',
              '| Group | Recordings | No difference | ' + ' | '.join(t['by']) + ' |', '| --- | --- | --- |' + ' --- |' * len(t['by'])]
    for g in GROUPS:
        lines.append('| %s | %d | %d | %s |' % (g, t['all'][g], t['good'][g], ' | '.join(str(by[g]) for by in t['by'].values())))
    lines += ['| **Together** | **%d** | **%d** | %s |' % (sum(t['all'].values()), sum(t['good'].values()), ' | '.join(
        '**%d**' % sum(by.values()) for by in t['by'].values())), '',
        'The columns of the boards say how many recordings each one played. Together they compared %s clocks, and %s. '
        'The %d recordings of devices come from %d files, because one long file is in two parts and one is there a second time with repaired pulses. The boards also got %s recordings '
        'with one planted error, and reported every one at the right clock.' % (
            format(t['clocks'], ','), '%s differ' % format(t['wrong'], ',') if t['wrong'] else 'none differs', t['all']['Recordings'], t['devices'],
            format(t['control'], ','))]
    if t['card']:
        lines += ['', '**The flash memory of the card**, a real part. Right pieces of 100:', '', '| Speed | Maker and type | ' + ' | '.join(t['card']) + ' |',
                  '| --- | --- |' + ' --- |' * len(t['card'])]
        for k, speed in enumerate(r['speed'] for r in next(iter(t['card'].values()))):
            row = [rs[k] for rs in t['card'].values()]
            lines.append('| %s | `%s` | %s |' % (speed, '`, `'.join(sorted({r['id'] for r in row})), ' | '.join(
                '%d%s' % (r['right'], '' if r['result'] == 'pass' else ', **fail**') for r in row)))
        every = [r for rs in t['card'].values() for r in rs]
        lines += ['', 'Together %d of %d pieces, %s bytes, are what openFPGALoader read.' % (
            sum(r['right'] for r in every), sum(r['reads'] for r in every), format(sum(r['bytes'] for r in every), ','))]
    if t['others']:
        lines += ['', '**Modbus and keys from Linux:**', '', '| Test | What | ' + ' | '.join(t['others']) + ' |', '| --- | --- |' + ' --- |' * len(t['others'])]
        for test, count, what in (('modbus', 'requests', 'requests of `pymodbus` answered'), ('remote', 'keys', 'infrared keys of `ir-ctl` read')):
            row = {b: next(r for r in rs if r['test'] == test) for b, rs in t['others'].items()}
            lines.append('| %s | %d %s | %s |' % (test, sum(sum(r[count].values()) for r in row.values() if r['result'] == 'pass'), what, ' | '.join(
                'pass' if r['result'] == 'pass' else '**fail**' for r in row.values())))
    for run, title in ('lines', 'the first run'), ('lines-2', 'the second run, with a register position for each device'):
        boards = t['lines'][run]
        if not boards:
            continue
        every = [(b, r) for b in boards for r in boards[b]]
        lines += ['', '**From a byte to the line of C, on Linux**, %s:' % title, '', '| Board | Programs | Bytes | Right process | Right line | Whole call stack |',
                  '| --- | --- | --- | --- | --- | --- |']
        for name, some in [(b, [r for b2, r in every if b2 == b]) for b in boards] + [('**Together**', [r for _, r in every])]:
            lines.append('| %s | %d | %s |' % (name, len(some), ' | '.join(str(sum(r[k] for r in some)) for k in ('bytes', 'pid', 'line', 'stack'))))
    return '\n'.join(lines)


def main():
    page = open(PAGE, encoding='utf-8').read()
    a, b = page.index(BEGIN) + len(BEGIN), page.index(END)
    new = page[:a] + '\n' + render() + '\n' + page[b:]
    if '--check' in sys.argv:
        if new != page:
            sys.exit('fpga/acorn/README.md is stale: run fpga/acorn/results.py')
        return
    with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new)
    print(render())


if __name__ == '__main__':
    main()
