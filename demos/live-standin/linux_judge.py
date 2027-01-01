"""What Linux says, against what the sensor had before it died."""

import collections
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import talk                         # noqa: E402


def one(folder, kind, loops):
    text, bench = (folder / (kind + '.guest')).read_text(errors='replace'), json.loads((folder / (kind + '.json')).read_text())
    assert 'linux: RESULT done' in text, text[-2000:]
    got, wrote = (re.findall(r'^%s (\S+)$' % k, text, re.M) for k in 'rw')
    # Each loop is a read and then a write, so the order says which reading belongs to which loop
    first = len(bench['writes']) - loops                # the driver writes before the first loop
    of = [[r for r, n in zip(bench['readings'], bench['before']) if n == first + k] for k in range(loops)]
    assert len(got) == len(wrote) == loops and all(of), (len(got), len(wrote), [len(r) for r in of])
    readings = [r[0] for r in of]
    reads = collections.Counter(talk.verdict(None if v == 'error' else int(v), r) for v, r in zip(got, readings))
    writes = collections.Counter(talk.written(v == 'ok', w) for v, w in zip(wrote, bench['writes'][-loops:]))
    return dict(reads=reads, writes=writes, loops=loops, again=sum(len(r) - 1 for r in of), deaths=bench['deaths'], linux=re.search(r'linux: (Linux [^,]+)', text)[1])


def main(folder, loops, *args):
    rows = {kind: one(pathlib.Path(folder), kind, int(loops)) for kind in ('standin', 'nothing')}
    for kind, row in rows.items():
        print('%-8s the sensor died %d times. Reads: %s. Writes: %s' % (kind, row['deaths'], *(
            ', '.join('%s %d' % p for p in sorted(row[k].items())) for k in ('reads', 'writes'))))
    if '--save' in args:
        (HERE / 'linux.json').write_text(json.dumps(rows, indent=1) + '\n')
    good, without = rows['standin'], rows['nothing']
    sys.exit(any(good[k][v] for k in ('reads', 'writes') for v in ('wrong', 'an error')) or not without['reads']['an error'])


if __name__ == '__main__':
    main(*sys.argv[1:])
