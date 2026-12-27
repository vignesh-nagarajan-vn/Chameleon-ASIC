"""What happened, and how it scores. Nobody types a result.

    python3 judge.py [NAME...]        the checks and the scores
    python3 judge.py --write          also results.json, and the table of README.md from it
    python3 judge.py --check [NAME...]    also fail if results.json says something else
    python3 judge.py --back NAME      the run that goes back from a later read
    python3 judge.py --table          fail if the table is not the one from results.json

For each bug: GDB's stop and call stack ($B/NAME-before/gdb.txt), the bytes that
sigrok reads from the recorded wires (lines.txt), and the lines that the fix
changed (from the driver before and after). score.py compares the last two. Then
the control: the driver after the fix must not stop, and send the right byte.
"""

import difflib
import json
import os
import pathlib
import re
import sys
import tomllib

from fetch import HERE, REPOSITORY, bugs, own
import score

sys.path.insert(0, str(HERE.parent.parent / 'tools'))
from chameleon import oracle  # noqa: E402

B = pathlib.Path(os.environ.get('B', HERE / 'build'))
RESULTS = HERE / 'results.json'
README = HERE / 'README.md'
SILENT = tomllib.loads((HERE / 'silent.toml').read_text())


def bus(path):
    """Every data byte that sigrok reads on the device's side of the bus:
    (write, device, register, index, value). The first byte after a write
    address is the register, as in ../wire-to-code/bench.py."""
    lines = [int(row.split()[1]) >> 2 & 3 for row in path.read_text().splitlines() if re.fullmatch(r'\d+ \d+', row)]
    samples = lines[:1] + [b for a, b in zip(lines, lines[1:]) if a != b]
    out, pointer, device, first, index = [], {}, None, False, 0
    for _, _, (kind, value) in oracle.decode('i2c', samples, 1_000_000, {'scl': 0, 'sda': 1}):
        if kind.startswith('ADDRESS'):
            device, first, index = value, kind == 'ADDRESS WRITE', 0
        elif kind == 'DATA WRITE' and first:
            pointer[device], first = value, False
        elif kind.startswith('DATA'):
            out.append((kind == 'DATA WRITE', device, pointer.get(device), index, value))
            index += 1
    return out


def sources(bug, side):
    """{path: text} of the driver's own files."""
    root = B / 'src' / bug['name'] / side
    return {path: (root / path).read_text() for f in sorted(root.rglob('*.[ch]'))
            if own(path := str(f.relative_to(root)), bug)}


def fix(bug):
    """The diff between the two drivers, and what score.py reads from it."""
    old, new = sources(bug, 'before'), sources(bug, 'after')
    diff = ''.join('\n'.join(difflib.unified_diff(
        old.get(path, '').split('\n'), new.get(path, '').split('\n'), 'a/' + path, 'b/' + path, lineterm='', n=3)) + '\n'
        for path in sorted(old.keys() | new.keys()) if old.get(path) != new.get(path))
    return old, diff, score.read_diff(diff)


def said(folder):
    text = (folder / 'gdb.txt').read_text()
    stops = [json.loads(row[2:]) for row in text.split('\n') if row.startswith('@@')]
    end = re.search(r'^started (-?\d+), prepared (-?\d+), returned (-?\d+)$', text, re.M)
    return stops[0] if stops else None, end and [int(v) for v in end.groups()]


def judge(bug):
    """The result of one bug: a dictionary, with the checks by name."""
    before, after = (B / ('%s-%s' % (bug['name'], side)) for side in ('before', 'after'))
    stop, end = said(before)
    control, control_end = said(after)
    old, _, changes = fix(bug)
    sent, fixed = bus(before / 'lines.txt'), bus(after / 'lines.txt')
    where = tuple(bug['at'])
    fine = [] if 'instead' in bug else [bug['right'], *bug.get('also', [])]
    right_place = tuple(bug.get('instead', where))
    stopped = bool(stop and stop['byte'])
    n = stop['byte'] if stopped else 0
    frames = [(name, path, line, values) for name, path, line, values in stop['stack'] if path in old] if stopped else []
    named = [score.score(path, line, old, changes) for _, path, line, _ in frames]
    device, register, index = where
    checks = {
        'GDB stopped, and the driver is in the call stack': stopped and bool(frames),
        'it stopped at a byte written to the right place': stopped and stop['kind'] == 'write'
        and stop['address'] == device << 16 | register << 8 | index,
        'the byte is not a right one': stopped and stop['value'] not in fine,
        'it is the wrong byte of the list': stopped and stop['value'] == bug['wrong'],
        'sigrok reads the same byte at the same place': 0 < n <= len(sent)
        and sent[n - 1] == (True, *where, stop['value']),
        'after the fix: the program ran to its end with no stop': bool(control) and not control['byte']
        and control['stack'][0][0] == 'finished' and control_end == [0, 0, 0],
        'after the fix: sigrok reads the right byte there':
        [b[4] for b in fixed if b[:4] == (True, *right_place)][-1:] == [bug['right']]
        and ('instead' not in bug or all(b[:4] != (True, *where) for b in fixed)),
    }
    if bug['name'] in SILENT:
        checks = {
            'the program ran to its end with no stop': bool(stop) and not stopped and end == [0, 0, 0]
            and stop['stack'][0][0] == 'finished',
            'sigrok reads one write less there than after the fix, and it is the right byte that is missing':
            [b[4] for b in sent if b[:4] == (True, *where)] + [bug['right']] ==
            [b[4] for b in fixed if b[:4] == (True, *where)],
            **dict(list(checks.items())[-2:])}
    out = dict(name=bug['name'], checks={text: bool(ok) for text, ok in checks.items()}, ended=end)
    if all(checks.values()) and stopped:
        strict, (best, up) = named[0], score.best(named)
        if best != 'Elsewhere':
            out['away'], out['length'] = away(*frames[up][1:3], old, changes)
        out.update(
            score=strict, best=best, up=up, byte=n, value=stop['value'],
            named=[[name, path, line, result] for (name, path, line, _), result in zip(frames, named)],
            fixed={path: [sorted(c.lines), sorted(c.gaps)] for path, c in changes.items()})
    return out


def away(path, line, old, changes):
    """(lines from here to the nearest changed line in the same function, lines of the function)"""
    first, last = score.Source(old[path]).function(line)[1]
    change = changes[path]
    return min(abs(n - line) for n in change.lines | change.gaps if first <= n <= last), last - first + 1


def judge_back(bug):
    """run.py --back: a stop at a read, and the write before it that made the byte wrong."""
    folder = B / (bug['name'] + '-back')
    stops = [json.loads(row[2:]) for row in (folder / 'gdb.txt').read_text().split('\n') if row.startswith('@@')]
    sent, where = bus(folder / 'lines.txt'), tuple(bug['at'])
    old = sources(bug, 'before')
    read, write = stops if len(stops) == 2 else ({'byte': 0, 'stack': []},) * 2
    straight = [f for f in said(B / (bug['name'] + '-before'))[0]['stack'] if f[1] in old]
    writes = [n for n, b in enumerate(sent, 1) if b[:4] == (True, *where)]
    checks = {
        'GDB stopped at a read of the wrong byte': bool(read['byte']) and read['kind'] == 'read'
        and read['value'] == bug['wrong'],
        'sigrok reads the same byte there': bool(read['byte'])
        and sent[read['byte'] - 1:read['byte']] == [(False, *where, bug['wrong'])],
        'going back stopped at the last write of it, and sigrok agrees': bool(write['byte'])
        and write['kind'] == 'write' and writes[-1:] == [write['byte']] and write['byte'] < read['byte']
        and sent[write['byte'] - 1] == (True, *where, bug['wrong']),
        'the driver has the same lines in the call stack as in the run without going back':
        [f[:3] for f in write['stack'] if f[1] in old] == [f[:3] for f in straight] != [],
    }
    print('\n%s, back from the read at byte %s to the write at byte %s:' % (bug['name'], read['byte'], write['byte']))
    for text, ok in checks.items():
        print('  %-4s %s' % ('ok' if ok else 'FAIL', text))
    return all(checks.values())


def spans(numbers):
    """[3, 4, 5, 9] as 3-5, 9"""
    out = []
    for n in sorted(numbers):
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ', '.join('%d' % a if a == b else '%d-%d' % (a, b) for a, b in out)


def table(results, project):
    """One table of README.md, from results.json and the list."""
    listed = bugs(project)
    rows = ['| Driver and fix | Wrong byte | Right byte | Chameleon named | The fix changed | Score | Best line in the call stack |',
            '|---|---|---|---|---|---|---|']
    done = []
    for bug in listed:
        name, r = bug['name'], results.get(bug['name'], {})
        link = '[`%s`](https://github.com/%s/commit/%s)' % (name, REPOSITORY[project], bug['commit'])
        right = '`0x%02X`' % bug['right'] + (' in register `0x%02X`' % bug['instead'][1] if 'instead' in bug else '')
        if 'score' not in r:
            rows.append('| %s | `0x%02X` | %s | | | **Not run** | %s |' % (link, bug['wrong'], right, SILENT.get(name, 'A check failed')))
            continue
        done.append(r)
        function, path, line, _ = r['named'][0]
        changed = []
        for file, (lines, gaps) in r['fixed'].items():
            told = [spans(lines)] if lines else []
            told += ['new lines after ' + spans(gaps)] if gaps else []
            changed.append('%s: %s' % (file.rpartition('/')[2], ', '.join(told)))
        best = next((n, *f) for n, f in enumerate(r['named']) if f[3] == r['best'])
        up = 'the same' if best[0] == 0 else '**%s**, %d call%s up: `%s`, line %d' % (
            r['best'], best[0], 's' * (best[0] > 1), best[1], best[3])
        rows.append('| %s | `0x%02X` | %s | `%s`, %s:%d | %s | **%s** | %s |' % (
            link, r['value'], right, function, path.rpartition('/')[2], line, '; '.join(changed), r['score'],
            'none' if r['best'] == 'Elsewhere' else up))
    near = sorted(r['away'] for r in done if 'away' in r)
    long = sorted(r['length'] for r in done if 'away' in r)
    strict = sum(r['score'] != 'Elsewhere' for r in done)
    wide = sum(r['best'] != 'Elsewhere' for r in done)
    return '\n'.join([*rows, '', '%d bugs on the list, %d with a wrong byte on the bus. The innermost line of the driver is in the code that the fix '
                      'changed in **%d of %d**. Some line of the call stack is in **%d of %d**. There, the nearest changed line is %d to %d lines '
                      'away, and %d or less in half of them. The functions have %d to %d lines.' % (
                          len(listed), len(done), strict, len(done), wide, len(done), near[0], near[-1],
                          near[(len(near) - 1) // 2], long[0], long[-1])])


def paged(text, results):
    for project in REPOSITORY:
        start, end = '<!-- table %s: judge.py --write -->\n' % project, '\n<!-- end of table -->'
        head, _, rest = text.partition(start)
        _, _, tail = rest.partition(end)
        assert tail, 'README.md has no place for the table of ' + project
        text = head + start + table(results, project) + end + tail
    return text


def main(arguments):
    if '--table' in arguments:
        text = README.read_text()
        fresh = text == paged(text, json.loads(RESULTS.read_text()))
        print('judge.py: the table of README.md is', 'up to date' if fresh else 'STALE. Run judge.py --write')
        return not fresh
    names = [a for a in arguments if not a.startswith('--')]
    if '--back' in arguments:
        return not all([judge_back(bug) for bug in bugs() if bug['name'] in names])
    failed, results = False, {}
    for bug in bugs():
        if names and bug['name'] not in names or not (B / ('%s-after/gdb.txt' % bug['name'])).exists():
            continue
        r = results[bug['name']] = judge(bug)
        silent = bug['name'] in SILENT and all(r['checks'].values())
        print('\n%s: %s' % (bug['name'], r.get('score', 'Not run: no wrong byte' if silent else 'NO RESULT')))
        for text, ok in r['checks'].items():
            print('  %-4s %s' % ('ok' if ok else 'FAIL', text))
            failed |= not ok
        for name, path, line, result in r.get('named', []):
            print('       %-10s %s, %s:%d' % (result, name, path, line))
    missing = set(names) - set(results)
    if missing:
        print('no run of', ', '.join(sorted(missing)))
    done = [r for r in results.values() if 'score' in r]
    hits = [r for r in done if r['score'] != 'Elsewhere']
    print('\n%d of %d with a result. The innermost line of the driver names the changed code in %d. '
          'Somewhere in the call stack it is there in %d.' % (
              len(done), len(results), len(hits), sum(r['best'] != 'Elsewhere' for r in done)))
    if '--check' in arguments:
        kept = json.loads(RESULTS.read_text())
        for name, r in results.items():
            keys = 'score', 'best', 'up', 'value', 'named', 'fixed', 'away', 'length'
            if any(r.get(key) != kept.get(name, {}).get(key) for key in keys):
                print('%s: results.json says something else' % name)
                failed = True
    if '--write' in arguments:
        RESULTS.write_text(json.dumps(results, indent=1) + '\n')
        README.write_text(paged(README.read_text(), results))
    return failed or bool(missing) or not results


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
