"""Planted faults: does judge.py notice when something does not fit?

    python3 plant.py NAME            on the recordings of run.py, no new simulation
    python3 plant.py --run NAME      a list entry with the wrong expected byte, simulated

Each fault has to make the checks named here fail, and no others. The second form
swaps the right and the wrong byte of the list. Then GDB must run past the bug, and
must stop in the driver after the fix.
"""

import copy
import os
import subprocess
import sys

import judge as judging
from fetch import HERE, bugs

STOP = 'GDB stopped, and the driver is in the call stack'
PLACE = 'it stopped at a byte written to the right place'
WRONG = 'the byte is not a right one'
LISTED = 'it is the wrong byte of the list'
SIGROK = 'sigrok reads the same byte at the same place'
ENDED = 'after the fix: the program ran to its end with no stop'
RIGHT = 'after the fix: sigrok reads the right byte there'


def check(text, bug, expected):
    failed = {name for name, ok in judging.judge(bug)['checks'].items() if not ok}
    fine = failed == set(expected)
    print('plant.py: %s: %s' % (text, 'as expected' if fine else 'NOT AS EXPECTED: %s' % (failed or 'nothing failed')))
    return fine


def recorded(bug):
    device, register, index = bug['at']
    folder = judging.B / (bug['name'] + '-before')
    kept = {name: (folder / name).read_text() for name in ('gdb.txt', 'lines.txt')}
    fine = [check('no fault', bug, []),
            check('another wrong byte in the list', dict(bug, wrong=bug['wrong'] ^ 1), [LISTED]),
            check('another right byte in the list', dict(bug, right=bug['right'] ^ 1), [RIGHT]),
            check('the next register in the list', dict(bug, at=[device, register + 1, index]),
                  [PLACE, SIGROK, RIGHT])]
    value = '"value": %d' % bug['wrong']
    assert value in kept['gdb.txt']
    try:            # GDB and the wires tell two stories
        (folder / 'gdb.txt').write_text(kept['gdb.txt'].replace(value, '"value": %d' % (bug['wrong'] ^ 1)))
        fine.append(check('GDB reports another byte than the wires', bug, [LISTED, SIGROK]))
        (folder / 'gdb.txt').write_text(kept['gdb.txt'])
        rows = kept['lines.txt'].splitlines(True)
        (folder / 'lines.txt').write_text(''.join(rows[:len(rows) // 4]))
        fine.append(check('the wires are cut off before the byte', bug, [SIGROK]))
    finally:
        for name, text in kept.items():
            (folder / name).write_text(text)
    sources = judging.sources       # the driver was not repaired after all
    judging.sources = lambda b, side: sources(b, 'before')
    unrepaired = copy.copy(judging.judge(bug)).get('score')
    judging.sources = sources
    print('plant.py: a fix that changes nothing scores %s' % unrepaired)
    return all(fine) and unrepaired == 'Elsewhere'


def simulated(bug):
    done = subprocess.run([sys.executable, str(HERE / 'run.py'), bug['name']], env=dict(os.environ, SWAP='1'))
    return done.returncode == 0 and check(
        'right and wrong byte swapped in the list', dict(bug, right=bug['wrong'], wrong=bug['right']),
        [STOP, PLACE, WRONG, LISTED, SIGROK, ENDED, RIGHT])


if __name__ == '__main__':
    name = sys.argv[-1]
    bug = next(b for b in bugs() if b['name'] == name)
    sys.exit(not (simulated if '--run' in sys.argv else recorded)(bug))
