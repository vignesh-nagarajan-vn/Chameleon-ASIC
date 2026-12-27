"""What happened, and how it scores. Nobody types a result.

    python3 judge.py [NAME...] [--write]      --write: results.json and the table of README.md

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

from fetch import HERE, bugs, own
import score

sys.path.insert(0, str(HERE.parent.parent / 'tools'))
from chameleon import oracle  # noqa: E402

B = pathlib.Path(os.environ.get('B', HERE / 'build'))
RESULTS = HERE / 'results.json'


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
    fine = [bug['right'], *bug.get('also', [])]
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
        [b[4] for b in fixed if b[:4] == (True, *where)][-1:] == [bug['right']],
    }
    out = dict(name=bug['name'], checks={text: bool(ok) for text, ok in checks.items()}, ended=end)
    if all(checks.values()):
        strict, (best, up) = named[0], score.best(named)
        out.update(
            score=strict, best=best, up=up, byte=n, value=stop['value'],
            named=[[name, path, line, result] for (name, path, line, _), result in zip(frames, named)],
            fixed={path: [sorted(c.lines), sorted(c.gaps)] for path, c in changes.items()})
    return out


def main(arguments):
    names = [a for a in arguments if not a.startswith('--')]
    failed, results = False, {}
    for bug in bugs():
        if names and bug['name'] not in names or not (B / ('%s-after/gdb.txt' % bug['name'])).exists():
            continue
        r = results[bug['name']] = judge(bug)
        print('\n%s: %s' % (bug['name'], r.get('score', 'NO RESULT')))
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
    if '--write' in arguments:
        RESULTS.write_text(json.dumps(results, indent=1) + '\n')
    return failed or bool(missing) or not results


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
