"""Found beside the wrong bytes: the MAX17262 driver, a correct device and a clean
bus. From 2.147 A on, the current no longer fits the driver's 32-bit number of
nanoamperes. No simulated chip is involved, only the replay.

    python3 beside.py"""

import json
import os
import subprocess

from judge import rounds
from runs import B

STEP = 0.15625                          # mA for each step of the register


def reading(raw):
    out = subprocess.run([os.path.join(B, 'replay-max17262', 'replay'), '-1', '0', 'once'], check=True,
                         env=dict(os.environ, CURRENT=str(raw)), capture_output=True, text=True).stdout
    fetch, values = next(rounds(json.loads(out)['result']))
    rc, (whole, millionths) = values[1]
    assert fetch == rc == 0
    return whole + millionths / 1e6


wrong = 0
print('beside: current in the battery -> what max17262.c gives, in mA')
for raw in (-1280, -13743, -13744, -16000, -19200):
    got = reading(raw)
    wrong += abs(got - raw * STEP) > 1
    print('beside: %10.1f -> %10.1f%s' % (raw * STEP, got, '  wrong, and no error' if abs(got - raw * STEP) > 1 else ''))
raise SystemExit(wrong != 3)
