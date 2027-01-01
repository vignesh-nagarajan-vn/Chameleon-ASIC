"""What Linux says, against what the sensor had and what sigrok reads at the sensor's pins."""

import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / 'tools')]
import talk                         # noqa: E402
from chameleon import oracle        # noqa: E402


def limits(path, shift):
    """The values written to the sensor's limit, as sigrok reads one side of the bus."""
    lines = [int(row.split()[1]) >> shift & 3 for row in path.read_text().splitlines()]
    samples = [lines[0]] + [b for a, b in zip(lines, lines[1:]) if a != b]
    found, now = [], None
    for _, _, (kind, *value) in oracle.decode('i2c', samples, 1_000_000, {'scl': 0, 'sda': 1}):
        if kind == 'START':
            now = []
        elif kind == 'DATA WRITE' and now is not None:
            now.append(value[0])
        elif kind in ('STOP', 'START REPEAT'):
            if now and now[0] == talk.LIMIT and len(now) == 3:
                found.append((now[1] << 8 | now[2]) // 128 * 500)
            now = []
    return found


def main(folder, loops, *args):
    folder, seed = pathlib.Path(folder), '1'
    text, bench = (folder / (seed + '.guest')).read_text(errors='replace'), json.loads((folder / (seed + '.json')).read_text())
    assert 'linux: RESULT done' in text, text[-2000:]
    got, wrote = ([int(v) for v in re.findall(r'^%s (-?\d+)$' % k, text, re.M)] for k in 'rw')
    readings = bench['readings'][-int(loops):]          # the driver may read before the first line
    right = sum(value in {0: [true + 64000], 1: [true], None: [true, true + 64000]}[program] for value, (true, program) in zip(got, readings))
    sides = [limits(folder / (seed + '.lines'), shift)[-len(wrote):] for shift in (0, 2)]
    held = sorted(bench['held'])
    row = dict(loops=int(loops), swaps=len(held), readings=len(got), readings_right=right, inside=sum(p is None for _, p in readings),
               limits=len(wrote), limits_right=sum(a == b == c for a, b, c in zip(wrote, *sides)), held=[held[0], held[len(held) // 2], held[-1]],
               places=bench['places'], errors=int(re.search(r'errors in dmesg: (\d+)', text)[1]), linux=re.search(r'linux: (Linux [^,]+)', text)[1])
    print('%(swaps)d swaps. Linux read %(readings)d temperatures, %(readings_right)d right, and wrote %(limits)d limits, %(limits_right)d right. '
          'Errors in its log: %(errors)d' % row)
    print('SCL was held for %d to %d clocks, half of the times up to %d' % (held[0], held[-1], held[len(held) // 2]))
    talk.show(((kind, bit), n) for kind, bit, n in row['places'])
    if '--save' in args:
        (HERE / 'linux.json').write_text(json.dumps(row, indent=1) + '\n')
    sys.exit(not (right == len(got) == int(loops) == len(wrote) == row['limits_right'] and row['errors'] == 0 and len(held) >= int(loops) // 2))


if __name__ == '__main__':
    main(*sys.argv[1:])
