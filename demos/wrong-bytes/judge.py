"""Read the runs, sort them, print the table, and fail if a control breaks.

    python3 judge.py [--short] [--write]     --write: also results.md

What a run is called. The first that fits counts:
  outside      the driver read or wrote outside its memory
  hangs        no end after four times the usual time (chip) or 20,000 bytes (replay)
  stays wrong  a wrong value with no error, also in a later reading, when the
               device's answers were right again
  wrong        a wrong value with no error, in the reading of the changed byte
  error        an error code, and no wrong value without one
  bad setting  right values, but the driver has left a wrong setting in the device
  reads again  right values, with more bytes on the bus than usual
  no effect    right values

A value is wrong if it differs from the run without a change, and the calls that
gave it returned 0."""

import collections
import json
import os
import sys

from runs import B, HERE, ROUNDS, VALUES
from sweep import DRIVERS, PLANTED

KINDS = ['no effect', 'reads again', 'bad setting', 'error', 'wrong', 'stays wrong', 'hangs', 'outside']
SILENT = KINDS[4:] + ['bad setting']

# What the simulated devices measure, in the units in which the drivers answer.
# The BMP180 has the well-known example of its data sheet: 15.0 degrees, 69,964 Pa.
TRUTH = {
    'ina219': [12.0, 0.1234, 14.808, 1.234],            # V, V, W, A
    'th02': [25.5, 45.0], 'ens210': [21.5, 40.0], 'ens210-single': [21.5, 40.0],
    'bmp180': [15.0, 69.964], 'dht20': [25.0, 45.0], 'dht20-crc': [25.0, 45.0],
    'max17262': [3.9, -200.0, 60.0, 25.5, 2.95, 1.8, 32400, 0, 12.34, 3.0, 2000],
    'pmsa003i': [11, 265, 29, 12, 270, 31, 1830, 540, 96, 14, 6, 3],
    'bq27z746': [3_900_000, -215_000, 1_800_000, 61, 2981],
}
CODES = [2] + [9 + r * (1 + 3 * VALUES) + i for r in range(ROUNDS) for i in range(1 + VALUES)]
CLOSE = 0.006                           # the devices and the drivers round


def rounds(result):
    """For each reading: (fetch, [(rc, value)...])."""
    for r in range(ROUNDS):
        at = 9 + r * (1 + 3 * VALUES)
        rc = result[at + 1:at + 1 + VALUES]
        v = result[at + 1 + VALUES:at + 1 + 3 * VALUES]
        yield result[at], list(zip(rc, zip(v[::2], v[1::2])))


def sort(run, base, stage):
    """`stage` is the reading of the changed byte: 0 is the start."""
    if run['end'] != 'done':
        return run['end']
    wrong, errors = [], run['result'][2] != 0
    if not errors:
        for n, ((fetch, got), (_, right)) in enumerate(zip(rounds(run['result']), rounds(base['result']))):
            if fetch:
                errors = True
                continue
            errors |= any(rc for rc, _ in got)
            if any(not a[0] and a[1] != b[1] for a, b in zip(got, right)):
                wrong.append(n + 1)
    if wrong:
        return 'stays wrong' if max(wrong) > max(stage, 1) else 'wrong'
    if errors:
        return 'error'
    if run['settings'] != base['settings']:
        return 'bad setting'
    return 'reads again' if run['sent'] > base['sent'] else 'no effect'


def load(kind, name):
    path = os.path.join(B, '%s-%s.jsonl' % (kind, name))
    if not os.path.exists(path):
        sys.exit('judge.py: no %s. Run sweep.py first' % path)
    with open(path) as f:
        found = [json.loads(line) for line in f]
    if kind == 'chip':
        found[0]['sent'] = len(found[0]['order'])
        for run in found:                   # -ETIMEDOUT: 116 in Zephyr's C library, 110 on Linux
            for i in CODES:
                run['result'][i] = -110 if run['result'][i] == -116 else run['result'][i]
    return found[0], found[1:]


def true_values(name, base):
    got = [v[0] + v[1] / 1e6 for _, v in next(rounds(base['result']))[1]]
    return base['end'] == 'done' and all(
        abs(g - t) <= CLOSE * max(abs(t), 1e-9) for g, t in zip(got, TRUTH[name]))


def places(name):
    """For each byte that the device sends: the line in the driver's outermost
    function, from GDB. The helpers below it are the same for many bytes."""
    path = os.path.join(B, 'where-%s.json' % name)
    if not os.path.exists(path):
        return []
    with open(path) as f:
        found = json.load(f)
    return [next((s for s in reversed(b['stack']) if '/sensor/' in s or '/fuel_gauge/' in s), '? ?')
            for b in found]


def share(part, whole):
    return '' if not part else '<1%' if part < whole / 200 else '%.0f%%' % (100 * part / whole)


def main(*options):
    checks, table, lines = [], [], []
    for name in DRIVERS + PLANTED:
        base, runs = load('replay', name)
        chip_base, chip = load('chip', name)
        twin = {(r['k'], r['value'], r['always']): r for r in runs}
        stage = {r['k']: r['stage'] for r in runs if r['stage'] >= 0}
        for r in runs:
            r['kind'] = sort(r, base, r['stage'])
        for r in chip:
            r['kind'] = sort(r, chip_base, stage.get(r['k'], 1))   # all of them went outside in the replay
        if name in TRUTH:
            checks.append(('%s: right values without a change, on the chip and in the replay' % name,
                           true_values(name, base) and base['result'] == chip_base['result']))
        differ = [r for r in chip if 'outside' not in (r['kind'], twin[r['k'], r['value'], r['always']]['kind'])
                  and any(r[x] != twin[r['k'], r['value'], r['always']][x] for x in
                          (['end'] if r['end'] == 'hangs' else ['end', 'result', 'settings', 'sent']))]
        checks.append(('%s: all %d runs on the chip end as in the replay' % (name, len(chip)), not differ))
        asked = chip_base.get('asked', len(chip_base['order']))     # the short form stops after the first reading
        checks.append(('%s: each of the first %d of %d bytes changed on the chip' % (name, asked, len(chip_base['order'])),
                       0 < asked and {r['k'] for r in chip} == set(range(asked))))
        once = collections.Counter(r['kind'] for r in runs if not r['always'])
        good = collections.Counter(r['kind'] for r in runs if r['always'])
        on_chip = collections.Counter(r['kind'] for r in chip)
        if name in PLANTED:
            real = name.split('-')[0]
            bad = 'outside' if 'length' in name else 'wrong'
            count = once[bad] if bad == 'outside' else on_chip[bad]
            checks.append(('planted in %s: %d runs %s' % (name, count, bad), count > 0))
            continue
        total = sum(once.values())
        table.append([name, len(chip_base['order']), len(chip), share(once['error'], total),
                      share(once['no effect'] + once['reads again'], total), share(once['wrong'], total),
                      share(once['stays wrong'], total), share(once['bad setting'], total),
                      once['hangs'] or '', share(good['hangs'], sum(good.values()))])
        at = places(name)
        if not at:
            continue                        # the short form has no GDB
        by = collections.defaultdict(collections.Counter)
        for r in runs:
            if r['kind'] in ('hangs', 'outside') or not r['always'] and r['kind'] in SILENT:
                by[at[r['k']]][r['kind'] + (', byte stays wrong' if r['always'] else '')] += 1
        lines += [(name, line, dict(c)) for line, c in sorted(by.items())]
    base, real_ones = load('replay', 'pmsa003i')
    checks.append(('the same driver without the planted mistakes: no wrong value and nothing outside',
                   not any(sort(r, base, r['stage']) in SILENT for r in real_ones)))
    out = ['| Driver | Bytes sent | Runs on the chip | Error | Right values | Wrong once | Stays wrong '
           '| Wrong setting left | Hangs | Hangs if the byte stays wrong |', '|' + '---|' * 10]
    out += ['| ' + ' | '.join(str(c) for c in row) + ' |' for row in table]
    if lines:
        out += ['', 'Replay, all other values. Each line of driver code that asked for a byte, from '
                'the call stack while the chip held the bus:', '',
                '| Driver | Line | Runs |', '|---|---|---|']
    for name, line, c in lines:
        function, place = line.split(' ')
        out.append('| %s | `%s`, `%s` | %s |' % (name, function, place.split('/')[-1], ', '.join(
            '%s: %d' % (k, n) for k, n in sorted(c.items()))))
    print('\n'.join(out) + '\n')
    for text, ok in checks:
        print('judge: %s  %s' % ('ok  ' if ok else 'FAIL', text))
    if '--write' in options:
        with open(os.path.join(HERE, 'results.md'), 'w') as f:
            f.write('# Every Outcome\n\nWritten by `judge.py --write` from the full run. The words are explained '
                    'in the [README](README.md).\n\n' + '\n'.join(out) + '\n')
    sys.exit(any(not ok for _, ok in checks))


if __name__ == '__main__':
    main(*sys.argv[1:])
