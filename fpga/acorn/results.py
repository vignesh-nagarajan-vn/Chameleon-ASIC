"""Writes the results of README.md from what the boards said (results/).

    results.py            write the tables
    results.py --check    fail if the page is stale

results/replay/*.json     one file of replay.py for each board and set of recordings
results/live/BOARD.jsonl  what pi/drivers.py and pi/debug.py printed, one line for each test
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


def load():
    replay = [json.load(open(p)) for p in sorted(glob.glob(os.path.join(HERE, 'results', 'replay', '*.json')))]
    live = {os.path.basename(p)[:-6]: [json.loads(line) for line in open(p)]
            for p in sorted(glob.glob(os.path.join(HERE, 'results', 'live', '*.jsonl')))}
    return replay, live


def count(replay):
    """{group: {name: [(board, row)]}}. The replay of a board counts if it caught every planted error."""
    modules, found = lists(), collections.defaultdict(lambda: collections.defaultdict(list))
    for part in replay:
        assert all(c['found'] for side in part['control'].values() for c in side), (part['board'], part['packs'])
        for name, row in part['rows'].items():
            found[group(name, modules)][name].append((board(part), row))
    return found


def board(part):
    return re.sub(r'.*-', '', part['board'])


def totals():
    """For scripts/evidence.py."""
    replay, live = load()
    found = count(replay)
    good = {g: sum(all(row['pass'] for _, row in rows) for rows in found[g].values()) for g in GROUPS}
    played = [(g, name, b, row) for g in found for name, rows in found[g].items() for b, row in rows]
    return dict(good=good, all={g: len(found[g]) for g in GROUPS}, runs=len(played),
                clocks=sum(row['clocks'] for *_, row in played), wrong=sum(row['wrong'] or 0 for *_, row in played),
                boards=sorted({board(p) for p in replay} | set(live)),
                sealed={b: sum(1 for rows in found['Sealed'].values() for b2, row in rows if b2 == b and row['pass'])
                        for b in sorted({board(p) for p in replay})},
                control=sum(len(side) for p in replay for side in p['control'].values()),
                caught=sum(c['found'] for p in replay for side in p['control'].values() for c in side),
                live={t: [sum(r['result'] == 'pass' for rows in live.values() for r in rows if r['test'] == t),
                          sum(1 for rows in live.values() for r in rows if r['test'] == t)]
                      for t in dict.fromkeys(r['test'] for rows in live.values() for r in rows)})


def render():
    t = totals()
    _, live = load()
    boards = t['boards']
    lines = ['**Linux and GDB.** One run on each board, at 60 MHz:', '',
             '| Test | ' + ' | '.join(boards) + ' |', '| --- |' + ' --- |' * len(boards)]
    for test in t['live']:
        row = []
        for b in boards:
            said = [r for r in live.get(b, []) if r['test'] == test]
            row.append(', '.join(r['result'] if r['result'] == 'pass' else '**%s**' % r['result'] for r in said) or 'not run')
        lines.append('| %s | %s |' % (test, ' | '.join(row)))
    lines += ['', '**Replay.** Every clock of a recording is compared, on all 24 output bits:', '',
              '| Group | On the boards | No difference |', '| --- | --- | --- |']
    for g in GROUPS:
        lines.append('| %s | %d | %d |' % (g, t['all'][g], t['good'][g]))
    lines += ['| **Together** | **%d** | **%d** |' % (sum(t['all'].values()), sum(t['good'].values())), '',
              '%s clocks were compared, %s of them on more than one board. %s differ. '
              'The boards got %d recordings with one planted error, and reported %d of them at the right clock.'
              % (format(t['clocks'], ','), 'some' if t['runs'] > sum(t['all'].values()) else 'none', format(t['wrong'], ',') if t['wrong'] else 'None',
                 t['control'], t['caught']), '',
              'The sealed group ran on every board: ' + ', '.join('%s %d of %d' % (b, n, t['all']['Sealed']) for b, n in t['sealed'].items()) + '.']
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
    print(json.dumps(totals()))


if __name__ == '__main__':
    main()
