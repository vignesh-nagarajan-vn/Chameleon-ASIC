"""Writes the tables of README.md from results/*.json. Nobody types a number there."""

import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
LISTS = (('first', 'the 20 of [real-bugs](../real-bugs/list.md)'), ('second', 'the 24 of [author](../author/exam/list.md)'))
WHERE = {'ltc2451': 'LTC2451', 'cf1133': 'CF1133', 'bq274xx-time': 'BQ274xx', 'fxas21002': 'FXAS21002', 'hdc302x': 'HDC302x'}


def load(name):
    path = HERE / 'results' / (name + '.json')
    return json.loads(path.read_text()) if path.exists() else {}


def table(head, rows):
    return ['| %s |' % ' | '.join(head), '|%s' % (' --- |' * len(head))] + ['| %s |' % ' | '.join(map(str, row)) for row in rows]


def of(n, total):
    return '%d of %d' % (n, total)


# What rules.md predicted, in the order of the rows
PREDICTED = (('17 or 18', '2', '', '', '', '', '', '', '', '', '', '0 to 2 of 60', '2 to 6 of 20', '', '', '0', '', '0', '0'),
             ('21 to 24', '', '', '', '', '', '', '', '', '', '', '0 to 4 of 72', '2 to 6 of 24', '', '', '0', '', '0 to 2', '0 to 2'))


def useful(bug):
    return bug['live']['stack'] or bug['live']['chain']


def summary():
    rows = ['**Good runs:** at the byte', 'the byte that is missing is named', 'earlier, useful: the fix is in the code there', 'earlier, harmless: it is not',
            'later', 'nothing, or something else', 'at the byte, as scored first ([why](#results))', 'the same stop in GDB, live', 'the fix is on the call stack there',
            'on the stack, or in the chain of `monitor author`', 'programs whose two good runs differ at all',
            '*false stops: runs of the repaired driver*', '*false stops: after a warm start*',
            '**Data sheet:** at the byte', 'nothing, because the wrong value is legal', '*false stops: runs of the repaired driver*',
            '**Rules of the bus:** bugs that break one', 'recordings in which one is named', '*the same with the repaired driver*']
    rows = [[row] for row in rows]
    for (name, _), predicted in zip(LISTS, PREDICTED):
        bugs = list(load(name).values())
        good, live, n = [b['good'] for b in bugs], [b['live'] for b in bugs], len(bugs)
        rules = [b['sheet'] for b in bugs if 'sheet' in b]
        early = [b for b in bugs if b['good']['verdict'] == 'earlier']

        def count(verdict, where=good):
            return sum(row['verdict'] == verdict for row in where)
        cells = [count('at the byte'), count('missing byte named'), sum(map(bool, map(useful, early))), sum(not useful(b) for b in early), count('later'),
                 count('never') + count('somewhere else'), sum(b['pushed'] == 'at the byte' for b in bugs),
                 of(sum(x['same'] for x in live), n), of(sum(x['stack'] for x in live), n), of(sum(map(bool, map(useful, bugs))), n), of(sum(g['differ'] for g in good), n),
                 of(sum(g['fixed'] for g in good), sum(g['of'] for g in good)), of(sum(bool(g['warm']) for g in good), n),
                 of(count('at the byte', rules), len(rules)), of(count('never', rules), len(rules)), of(sum(s['fixed'] for s in rules), sum(s['of'] for s in rules)),
                 'none', of(sum(bool(b['bus']['before']) for b in bugs), n), of(sum(bool(b['bus']['after']) for b in bugs), n)]
        assert len(cells) == len(rows) == len(predicted)
        for row, cell, guess in zip(rows, cells, predicted):
            row += [cell, guess]
    return table(['', LISTS[0][1], 'predicted', LISTS[1][1], 'predicted'], rows)


def early():
    """The bugs whose first stop is not the byte itself."""
    rows = ['`%s` at %d, before %d%s' % (name, b['good']['first'], b['target'], '' if useful(b) else ' (harmless)')
            for which, _ in LISTS for name, b in load(which).items() if b['good']['verdict'] in ('earlier', 'later')]
    return ['First stops that were not at the byte: %s.' % ', '.join(rows)]


def sheets():
    rows = ['%.0f%% for `%s`' % (100 * b['sheet']['planted'][0] / b['sheet']['planted'][1], name) for which, _ in LISTS for name, b in load(which).items() if 'sheet' in b]
    return ['It refuses %s. I predicted 10%% to 50%%.' % ', '.join(rows)]


def readings():
    data, out = load('readings'), []
    for tried, text in (True, 'The four drivers that I wrote the tool with (%s)'), (False, 'Four others (%s)'):
        rows = {n: r for n, r in data.items() if r['tried'] is tried}
        out.append('%s: %s runs stopped%s.' % (text % ', '.join('`%s`' % n for n in rows), of(sum(r['stops'] for r in rows.values()), sum(r['runs'] for r in rows.values())),
                                               '' if tried else ', predicted 0 to 6'))
    return [' '.join(out)]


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


PARTS = {'summary': summary, 'early': early, 'sheets': sheets, 'readings': readings, 'bus': bus}


def main(check=False):
    page = HERE / 'README.md'
    text = new = page.read_text()
    for name, part in PARTS.items():
        begin, end = '<!-- %s -->\n' % name, '<!-- end -->'
        new, n = re.subn(re.escape(begin) + '.*?' + re.escape(end), lambda _: begin + ''.join(row + '\n' for row in part()) + end, new, flags=re.S)
        assert n == 1, name
    for name, n in (('first', 20), ('second', 24), ('readings', 8)):
        assert len(load(name)) == n, 'results/%s.json has not all rows' % name
    if check:
        return new != text and bool(print('README.md is stale: python3 demos/suspect/exam.py page') or 1)
    page.write_text(new)
    return 0
