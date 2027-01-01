"""Writes the tables of README.md from results/*.json. Nobody types a number there."""

import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
LISTS = (('first', 'the 20 of [real-bugs](../real-bugs/list.md)'), ('second', 'the 24 of [author](../author/exam/list.md)'))
VERDICTS = ('at the byte', 'missing byte named', 'earlier', 'later', 'never', 'somewhere else')
WHERE = {'ltc2451': 'LTC2451', 'cf1133': 'CF1133', 'bq274xx-time': 'BQ274xx', 'fxas21002': 'FXAS21002', 'hdc302x': 'HDC302x'}


def load(name):
    path = HERE / 'results' / (name + '.json')
    return json.loads(path.read_text()) if path.exists() else {}


def table(head, rows):
    return ['| %s |' % ' | '.join(head), '|%s' % (' --- |' * len(head))] + ['| %s |' % ' | '.join(map(str, row)) for row in rows]


def of(n, total):
    return '%d of %d' % (n, total)


def summary():
    rows = [['good runs: where the first stop is, %s' % v] for v in VERDICTS]
    rows += [['the same in GDB, live'], ['the call stack there has code that the fix changed'], ['the stack or the chain of `monitor author` has it'],
             ['**false stops:** runs of the repaired driver with other readings that were stopped'], ['**false stops:** the same after a warm start'],
             ['bus: recordings with a broken rule, before the fix'], ['**false stops:** the same with the repaired driver']]
    for name, _ in LISTS:
        bugs = load(name)
        good, n = [b['good'] for b in bugs.values()], len(bugs)
        live = [b['live'] for b in bugs.values() if 'live' in b]
        cells = [sum(g['verdict'] == v for g in good) for v in VERDICTS] + [
            of(sum(x['same'] for x in live), len(live)), of(sum(x['stack'] for x in live), len(live)), of(sum(x['stack'] or x['chain'] for x in live), len(live)),
            of(sum(g['fixed'] for g in good), sum(g['of'] for g in good)), of(sum(bool(g['warm']) for g in good), n),
            of(sum(bool(b['bus']['before']) for b in bugs.values()), n), of(sum(bool(b['bus']['after']) for b in bugs.values()), n)]
        for row, cell in zip(rows, cells):
            row.append(cell if n else '')
    return table(['', *(title for _, title in LISTS)], rows)


def each():
    rows = []
    for name, bug in load('first').items():
        good, live, rules = bug['good'], bug.get('live', {}), bug.get('sheet')
        code = 'stack' if live.get('stack') else 'chain' if live.get('chain') else 'no'
        rows.append(['`%s`' % name, good['verdict'], good['first'] or '', bug['target'] or 'none', code if live.get('byte') else '',
                     good['fixed'] + bool(good['warm']), '%s, %d' % (rules['verdict'], rules['fixed']) if rules else ''])
    return table(['bug', 'good runs', 'first stop: byte', 'the wrong byte', 'code of the fix', 'false stops, of 4', 'sheet, and its false stops of 3'], rows)


def sheets():
    rows = []
    for name, _ in LISTS:
        for bug, row in load(name).items():
            if 'sheet' in row:
                s = row['sheet']
                rows.append(['`%s`' % bug, '[%s](sheets/%s.txt)' % (s['file'], s['file']), s['verdict'], of(s['fixed'], s['of']), '%.0f%%' % (100 * s['planted'][0] / s['planted'][1])])
    return table(['bug', 'sheet', 'first stop', 'repaired driver stopped', 'of all other values, in any byte, the sheet refuses'], rows)


def readings():
    data = load('readings')
    if not data:
        return []
    rows = [[title, ', '.join('`%s` %d' % (n, r['stops']) for n, r in data.items() if r['tried'] is tried),
             of(sum(r['stops'] for r in data.values() if r['tried'] is tried), sum(r['runs'] for r in data.values() if r['tried'] is tried))]
            for title, tried in (('I wrote the tool with these', True), ('first run after the rules', False))]
    return table(['drivers that read sensors, unchanged', 'runs stopped, of 8 each', 'false stops'], rows)


def bus():
    rows = []
    for name, row in load('bus').items():
        if row['planted']:
            continue
        rows.append([WHERE.get(name, name), row['rule'], 'yes' if row['before']['hit'] else 'no', row['before']['places'], row['after']['places']])
    faults = [r for r in load('bus').values() if r['planted'] and r['rule']]
    if faults:
        clean = load('bus')['planted-0']['before']['places']
        rows.append(['planted by me: %s' % ', '.join(r['rule'] for r in faults), '', of(sum(r['before']['hit'] for r in faults), len(faults)), sum(r['before']['places'] for r in faults), clean])
    return table(['driver', 'rule', 'named', 'places before', 'places after the fix'], rows)


PARTS = {'summary': summary, 'each': each, 'sheets': sheets, 'readings': readings, 'bus': bus}


def main(check=False):
    page = HERE / 'README.md'
    text = new = page.read_text()
    for name, part in PARTS.items():
        begin, end = '<!-- %s -->\n' % name, '<!-- end -->'
        new, n = re.subn(re.escape(begin) + '.*?' + re.escape(end), lambda _: begin + ''.join(row + '\n' for row in part()) + end, new, flags=re.S)
        assert n == 1, name
    for name, n in (('first', 20), ('second', 24)):
        assert len(load(name)) in (0, n), 'results/%s.json has not all bugs' % name
    if check:
        return new != text and bool(print('README.md is stale: python3 demos/suspect/exam.py page') or 1)
    page.write_text(new)
    return 0
