"""The recorded run for the website, from what GDB and the bus said.

    bash demos/wire-to-code/run.sh export export-fixed      # records and compares
    python3 demos/wire-to-code/export.py demos/wire-to-code/build --write

The first command records both programs and fails if the file for the website
tells another story. The second one writes the file from that recording. Clock
numbers and the place inside the wait loop differ from run to run, so those are
not compared. Nothing in the file is typed by hand.
"""

import datetime
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
from chameleon import oracle  # noqa: E402

PAGE = os.path.join(HERE, '..', '..', 'playground', 'web', 'code.json')
SOURCE = os.path.join(HERE, 'zephyr', 'thermostat.c')
RUNS = {'bug': 'export', 'fixed': 'export-fixed'}


def wire(changes):
    """The EEPROM's and the sensor's side of the bus: every change of a line as
    [clocks since the last one, SCL + 2 SDA], and the bytes that sigrok reads,
    as [first change, last change, kind, value]."""
    edges = []
    for clock, lines in changes:
        level = lines >> 2 & 3
        if not edges or edges[-1][1] != level:
            edges.append([clock, level])
    packets = oracle.decode('i2c', [level for _, level in edges], 1_000_000, {'scl': 0, 'sda': 1})
    kinds, parts, first = {'ADDRESS WRITE': 'to', 'ADDRESS READ': 'from', 'DATA READ': 'data'}, [], False
    for start, end, (kind, value) in packets:
        if kind.startswith(('ADDRESS', 'DATA')):
            name = 'pointer' if kind == 'DATA WRITE' and first else kinds.get(kind, 'data')
            parts.append([start, end, name, value])
            first = kind == 'ADDRESS WRITE'
        elif kind in ('START', 'START REPEAT', 'STOP'):
            parts.append([start, end, kind.split()[-1].lower(), None])
    start = edges[0][0]
    return [[clock - before, level] for (clock, level), before in
            zip(edges, [start] + [c for c, _ in edges])], parts


def shim():
    """The functions of our shim. A line of a file says less: the compiler puts
    lines of a header into the function that calls it."""
    names = set()
    for folder, _, files in os.walk(os.path.join(HERE, 'zephyr', 'shim')):
        for name in files:
            with open(os.path.join(folder, name)) as f:
                names |= set(re.findall(r'^(?:static |inline |const )*\w+ \*?(\w+)\([^;]*?\)\s*\{', f.read(), re.M))
    return names


def collect(folder):
    with open(os.path.join(folder, 'gdb.txt')) as f:
        said = [json.loads(row) for row in re.findall(r'@@(\{.*\})', f.read())]
    with open(os.path.join(folder, 'lines.txt')) as f:
        changes = [tuple(map(int, row.split())) for row in f if re.fullmatch(r'\d+ \d+\n', row)]
    with open(os.path.join(folder, 'bench.log')) as f:
        held = [float(ms) for ms in re.findall(r'held for ([\d.]+) ms', f.read())]
    edges, parts = wire(changes)
    places = sorted((s['at'] for s in said if 'at' in s), key=lambda at: at['byte'])
    data, ours = [part for part in parts if part[2] == 'data'], shim()
    for at in places:
        for frame in at['stack']:
            frame[3:] = ['program' if frame[1] == 'thermostat.c' else 'shim' if frame[0] in ours else 'Zephyr']
    assert [at['byte'] for at in places] == list(range(1, len(data) + 1)), 'a byte is missing'
    assert [at['value'] for at in places] == [part[3] for part in data], 'GDB and sigrok disagree'
    return dict(edges=edges, parts=parts, places=places, held=held[-1],
                who=next(s['who'] for s in said if 'who' in s))


def record(build):
    def ask(*command):
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.split('\n')[0]
    with open(SOURCE) as f:
        source = f.read()
    zephyr = os.path.join(build, 'zephyr-src')
    return dict(
        recorded=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d'),
        zephyr=ask('git', '-C', zephyr, 'rev-parse', 'HEAD'), gdb=ask('gdb-multiarch', '--version'),
        file=os.path.basename(SOURCE), source=source,
        runs={name: collect(os.path.join(build, scene)) for name, scene in RUNS.items()})


def story(run):
    """What has to be the same in every recording."""
    waits = ('i2c_set_scl', 'get_scl', 'k_cycle_get_32')
    return dict(
        who=run['who'], parts=[part[2:] for part in run['parts']],
        places=[{**at, 'stack': [frame for frame in at['stack'] if frame[0] not in waits]}
                for at in run['places']])


def compare(build, name):
    """None if the website shows what this recording shows, else the difference."""
    with open(PAGE) as f:
        page = json.load(f)
    with open(SOURCE) as f:
        if page['source'] != f.read():
            return 'the program has changed'
    new, old = story(collect(os.path.join(build, RUNS[name]))), story(page['runs'][name])
    for key in new:
        if new[key] != old[key]:
            if key != 'places':
                return '%s: %s there, %s here' % (key, old[key], new[key])
            return next('byte %d: %s there, %s here' % (a['byte'], b, a)
                        for a, b in zip(new[key], old[key]) if a != b)
    return None


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[2] != '--write':
        sys.exit(__doc__)
    with open(PAGE, 'w', newline='\n') as f:
        json.dump(record(sys.argv[1]), f, separators=(',', ':'))
        f.write('\n')
    print('wrote', os.path.relpath(PAGE), os.path.getsize(PAGE), 'bytes')
