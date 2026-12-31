"""The scenes of demos/wire-to-code/run.sh, with the bench that $B/obj/Vw2c_top names.

    python3 scenes.py [SCENE...]        session fixed zephyr zephyr-fixed live letgo zephyr-letgo

run.sh builds a simulator first, and a Raspberry Pi has none. The GDB commands are its files, the
session is the one of demos/real-bugs/run.py, and demos/wire-to-code/judge.py judges afterwards.
"""

import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / 'demos' / 'real-bugs'))
import run                                  # noqa: E402

SCENES = {                                  # run.sh: the program of each scene, and whether the bench lets go
    'session': ('thermostat', ''), 'live': ('thermostat', ''), 'fixed': ('fixed', ''), 'letgo': ('thermostat', '1'),
    'zephyr': ('zephyr', ''), 'zephyr-fixed': ('zephyr-fixed', ''), 'zephyr-letgo': ('zephyr', '1')}
W2C = ROOT / 'demos' / 'wire-to-code'


def scene(name, port, limit):
    program, let_go = SCENES[name]
    source = '%s:%s' % (run.B / 'zephyr-src', W2C / 'zephyr') if program.startswith('zephyr') else W2C / 'fw'
    os.environ['LET_GO'] = let_go
    began = time.monotonic()
    try:
        run.session(run.B / name, run.B / (program + '.elf'), '',
                    ['directory %s' % source, 'source %s' % (W2C / (name + '.gdb'))], port, limit)
    except (RuntimeError, subprocess.TimeoutExpired) as problem:
        print('scenes.py: %s: %s' % (name, problem), flush=True)
        return False
    print('scenes.py: %s, %.0f s' % (name, time.monotonic() - began), flush=True)
    return True


if __name__ == '__main__':
    limit = int(os.environ.get('LIMIT', 600))
    sys.exit(not all([scene(name, run.PORT + 3 * n, limit) for n, name in enumerate(sys.argv[1:] or SCENES)]))
