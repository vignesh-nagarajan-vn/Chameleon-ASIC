"""Runs a program on the simulated board and keeps what was on the bus.

    python3 demos/suspect/runs.py DEVICE PROGRAM.elf FOLDER [SEED [KEEP]]

The same as ../author/record.py, which does the work, on the board of build.sh: with another SEED
the device gives other readings and is busy for another number of polls. KEEP are registers that
the device kept from the run before, because it did not lose its power.
FOLDER/trace.json has the bytes, FOLDER/lines.txt the wires.
"""

import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
BUILD = pathlib.Path(os.environ.get('B', HERE / 'build'))
BUGS = pathlib.Path(os.environ.get('BUGS', HERE.parent / 'real-bugs' / 'build'))


def run(device, elf, folder, seed=0, keep=''):
    """The bytes of the run: [(device, read, register, index, value)]."""
    done = subprocess.run([sys.executable, str(HERE.parent / 'author' / 'record.py'), str(BUILD / 'obj' / 'Vw2c_top'), device, str(elf), str(folder)],
                          env=dict(os.environ, SEED=str(seed), KEEP=keep, QUIET='1200000'), capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError('%s, seed %s: %s' % (elf, seed, done.stderr[-500:]))
    return load(pathlib.Path(folder) / 'trace.json')


def load(path):
    return [tuple(event) for event in json.loads(pathlib.Path(path).read_text())]


def kept(events):
    """What the device has in its registers after a run, for KEEP: the last byte written to each."""
    last = {register + index: value for _, read, register, index, value in events if not read and register is not None}
    return ','.join('%x:%x' % pair for pair in sorted(last.items()) if pair[0] < 256)


if __name__ == '__main__':
    print('%d bytes' % len(run(*sys.argv[1:])))
