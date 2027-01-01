"""How long do the three controllers of this demo put up with a held clock line?

    python3 demos/i2c-block/patience/measure.py [CASE...] [--save]      poll, sleep, dma

It doubles the hold until the controller gives up, and then halves the distance. probe.py does it on the
bus alone. The answer is the number for `monitor patience`.

With EXPECTED=500 in the environment it tries only just above and just below 500 ms.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.dirname(HERE)
sys.path.insert(0, DEMO)
import session                              # noqa: E402

CASES = 'poll', 'sleep', 'dma'
RESULTS = os.path.join(HERE, 'results.json')


def main(words):
    save, cases = '--save' in words, [w for w in words if w != '--save'] or CASES
    subprocess.run(['bash', os.path.join(DEMO, 'build.sh')], check=True)
    found = {}
    if os.path.exists(RESULTS):
        with open(RESULTS) as f:
            found = json.load(f)
    for case in cases:
        folder = os.path.join(session.BUILD, 'patience', case)
        subprocess.run(['bash', os.path.join(DEMO, 'build.sh'), 'app', case, folder, 'programs/patience.c'], check=True)
        session.debug(folder, os.path.join(folder, 'zephyr', 'zephyr.elf'), os.path.join(HERE, 'start.gdb'),
                      int(os.environ.get('PORT', 9560)), bench_file='patience/probe.py', limit=3600)
        with open(os.path.join(folder, 'patience.json')) as f:
            found[case] = r = json.load(f)
        print('%s: %s' % (case, 'a hold of %.1f ms is fine, one of %.1f ms is not' % (r['good'], r['bad']) if r['bad']
                          else 'a hold of %.0f ms is fine. Longer ones were not tried' % r['good']), flush=True)
        if save:
            with open(RESULTS, 'w') as f:
                json.dump(found, f, indent=1)
                f.write('\n')


if __name__ == '__main__':
    main(sys.argv[1:])
