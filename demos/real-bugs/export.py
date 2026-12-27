"""One JSON file for each bug that ran, for a web page: web/NAME.json.

    python3 export.py [NAME...]       after run.py, from the same recordings

The format is that of ../../playground/web/code.json, with these differences:

- `runs.bug` and `runs.fixed` hold the messages around the wrong byte, and not the
  whole recording. `before` says how many bytes went over the bus earlier.
- `places` has the one byte where GDB stopped: `who`. It is the only one with a call
  stack. After the fix nothing stops, so `runs.fixed.places` is empty, and `at` in both
  runs is the number of the byte in `parts`, counting the parts of kind `data` from 1.
- A frame has a fifth value: the arguments and variables that GDB could read there.
- `file`, `first` and `source` are the lines around the innermost line of the driver.
  `excerpts` has the same for each line of the driver in the call stack.
- `fix` has the commit, its author, its date, the lines that it changed (numbers before
  the fix) and the diff of the driver.

The excerpts are from Zephyr (Apache-2.0) and RIOT (LGPL-2.1). `license` and `authors`
say so in each file. `zephyr` is the commit of the headers and of the I2C driver.
"""

import datetime
import importlib.util
import json
import re
import subprocess
import sys

from fetch import REPOSITORY
from judge import B, HERE, bugs, bus, fix, judge, said

W2C = HERE.parent / 'wire-to-code'
AROUND = 6                          # lines above and below


def sibling(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def listed():
    """{name: (author, date)} from the tables of list.md and riot.md."""
    row = re.compile(r'^\| \d+ \| \[`\w+`\]\(\S+\), (.+?), (\d{4}-\d\d-\d\d) \| `(\w+)`', re.M)
    return {name: (author, date) for author, date, name in row.findall((HERE / 'list.md').read_text() + (HERE / 'riot.md').read_text())}


def commits():
    """{(name, side): commit} from files.lock."""
    rows = [row.split() for row in (HERE / 'files.lock').read_text().splitlines() if row and row[0] != '#']
    return {(row[0], row[1]): row[2] for row in rows}


def window(folder, wire, n):
    """The messages around data byte n (from 1): the one before, its own and the next."""
    rows = [tuple(map(int, row.split())) for row in (folder / 'lines.txt').read_text().splitlines()
            if re.fullmatch(r'\d+ \d+', row)]
    edges, parts = wire(rows)
    data = [i for i, part in enumerate(parts) if part[2] == 'data']
    stops = [i for i, part in enumerate(parts) if part[2] == 'stop']
    here = data[n - 1]
    after = [i for i in stops if i > here]
    earlier = [i for i in stops if i < here]
    first = earlier[-2] + 1 if len(earlier) > 1 else 0
    last = after[min(1, len(after) - 1)]
    a, z = max(parts[first][0] - 1, 0), min(parts[last][1] + 1, len(edges) - 1)
    return dict(
        edges=[[0, edges[a][1]]] + edges[a + 1:z + 1],
        parts=[[p[0] - a, p[1] - a, *p[2:]] for p in parts[first:last + 1]],
        before=sum(i < first for i in data), at=sum(first <= i <= here for i in data))


def whose(path, driver):
    if path in driver:
        return 'driver'
    if path.startswith(('drivers/', 'include/')):
        return 'Zephyr'
    return 'program' if '/cases/' in path else 'shim'


def excerpt(text, line):
    rows = text.split('\n')
    first = max(line - AROUND, 1)
    return first, '\n'.join(rows[first - 1:line + AROUND])


def export(bug, wire, gdb, revision):
    result = judge(bug)
    if 'score' not in result:
        return None
    old, diff, changes = fix(bug)
    folder = {side: B / ('%s-%s' % (bug['name'], side)) for side in ('before', 'after')}
    stop, _ = said(folder['before'])
    device, register, index = bug['at']

    def right_byte():               # its number, as sigrok counts them
        place = (True, *bug.get('instead', bug['at']), bug['right'])
        return [n for n, b in enumerate(bus(folder['after'] / 'lines.txt'), 1) if b == place][-1]

    runs = {'bug': window(folder['before'], wire, stop['byte']),
            'fixed': window(folder['after'], wire, right_byte())}
    runs['bug'].update(who=stop['byte'], places=[dict(
        byte=stop['byte'], kind=stop['kind'], address=stop['address'], value=stop['value'],
        stack=[[name, path, line, whose(path, old), values] for name, path, line, values in stop['stack']],
        variables={})])
    held = re.findall(r'held for ([\d.]+) ms', (folder['before'] / 'bench.log').read_text())
    runs['bug']['held'], runs['fixed']['held'] = float(held[-1]), 0
    runs['fixed'].update(who=None, places=[])
    author, date = listed()[bug['name']]
    parent = commits()[bug['name'], 'before']
    pieces = [dict(function=name, file=path, line=line, result=score,
                   **dict(zip(('first', 'source'), excerpt(old[path], line))))
              for name, path, line, score in result['named']]
    return dict(
        project=bug['project'], recorded=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d'),
        zephyr=revision, driver=parent, gdb=gdb, name=bug['name'],
        what=bug['bug'], program=bug['call'], device=device, register=register, index=index,
        right=bug['right'], wrong=stop['value'], score=result['score'], best=result['best'], up=result['up'],
        file=pieces[0]['file'], line=pieces[0]['line'], first=pieces[0]['first'], source=pieces[0]['source'],
        excerpts=pieces,
        fix=dict(commit=bug['commit'], author=author, date=date,
                 url='https://github.com/%s/commit/%s' % (REPOSITORY[bug['project']], bug['commit']),
                 lines={path: sorted(change.lines) for path, change in changes.items()},
                 added_after={path: sorted(change.gaps) for path, change in changes.items()}, diff=diff),
        license={'zephyr': 'Apache-2.0', 'riot': 'LGPL-2.1-only'}[bug['project']],
        authors='The authors of https://github.com/' + REPOSITORY[bug['project']],
        runs=runs)


def main(names):
    wire = sibling('w2c_export', W2C / 'export.py').wire
    gdb = subprocess.run(['gdb-multiarch', '--version'], capture_output=True, text=True).stdout.split('\n')[0]
    revision = re.search(r'^REV=(\w+)', (HERE / 'build.sh').read_text(), re.M)[1]
    (HERE / 'web').mkdir(exist_ok=True)
    for bug in bugs():
        if (names and bug['name'] not in names) or not (B / ('%s-after/gdb.txt' % bug['name'])).exists():
            continue
        page = export(bug, wire, gdb, revision)
        if page:
            path = HERE / 'web' / (bug['name'] + '.json')
            path.write_text(json.dumps(page, separators=(',', ':')) + '\n')
            print('%s: %d bytes, %d edges' % (path.name, path.stat().st_size, len(page['runs']['bug']['edges'])))


if __name__ == '__main__':
    main(sys.argv[1:])
