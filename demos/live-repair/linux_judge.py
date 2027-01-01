"""What Linux read, against the temperature that the sensor had.

    python3 linux_judge.py FOLDER READS [--save]
"""

import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent


def one(folder, kind, reads):
    text = (folder / (kind + '.guest')).read_text(errors='replace')
    assert 'linux: RESULT done' in text, text[-2000:]
    got = [int(v) for v in re.findall(r'^r (-?\d+)$', text, re.M)]
    bench = json.loads((folder / (kind + '.json')).read_text())
    truth = bench['truth'][-reads:]             # the driver may read before the first line
    assert len(got) == len(truth) == reads, (len(got), len(truth))
    took = sorted(bench['clocks'][-reads:])
    return dict(reads=reads, right=sum(a == b for a, b in zip(got, truth)),
                lied=sum(a == b + 64000 for a, b in zip(got, truth)), different=len(set(truth)),
                clocks=[took[0], took[len(took) // 2], took[-1]],
                errors=int(re.search(r'errors in dmesg: (\d+)', text)[1]), linux=re.search(r'linux: (Linux [^,]+)', text)[1])


def main(folder, reads, *args):
    rows = {kind: one(pathlib.Path(folder), kind, int(reads)) for kind in ('repair', 'nothing')}
    for kind, r in rows.items():
        print('%-8s Linux read the right temperature %d of %d times, and one that was 64 degrees too high %d times. '
              'Clocks for one transfer: %d to %d, half of them up to %d' % (kind, r['right'], r['reads'], r['lied'], r['clocks'][0], r['clocks'][2], r['clocks'][1]))
    if '--save' in args:
        (HERE / 'linux.json').write_text(json.dumps(rows, indent=1) + '\n')
    sys.exit(not (rows['repair']['right'] == int(reads) and rows['nothing']['right'] == 0))


if __name__ == '__main__':
    main(*sys.argv[1:])
