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
    assert len(bench['readings']) - loops in (0, 1, 2), 'Linux read %d times' % len(bench['readings'])
    readings = bench['readings'][-loops:]               # the driver may read before the first line
    assert len(got) == len(wrote) == len(readings) == loops, (len(got), len(wrote), len(readings))
    reads = collections.Counter(talk.verdict(None if v == 'error' else int(v), r) for v, r in zip(got, readings))
    writes = collections.Counter(talk.written(v == 'ok', w) for v, w in zip(wrote, bench['writes'][-loops:]))
    return dict(reads=reads, writes=writes, loops=loops, deaths=bench['deaths'], linux=re.search(r'linux: (Linux [^,]+)', text)[1])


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
