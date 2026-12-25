"""Run demos/breakpoints and save what Linux and GDB print, with timestamps.

    python scripts/video/split.py out.json [run.sh or run-local.sh]

Both columns come from one real run, on one clock that starts when the guest
is ready. SCENE=reverse or SCENE=monitor takes that scene. Lines that are not
part of the session (firmware, warnings, the raw bytes of the monitor) are left
out, and so is GDB's `0x00500071 in ?? ()` after each stop of that scene. The run must
pass its own checks. Run it from the repository root.
"""
import json
import os
import subprocess
import sys
import time

# Relative on purpose: an absolute path would follow a symlink to a folder
# whose name can have spaces, and make cannot build there.
DEMO = os.path.join('demos', 'breakpoints')


class Tail:
    """The lines a growing file gets, with the time each was seen."""

    def __init__(self, path):
        self.path, self.at, self.rest, self.lines = path, 0, '', []

    def look(self, now):
        if not os.path.exists(self.path):
            return
        with open(self.path, 'rb') as f:
            f.seek(self.at)
            data = f.read()
        self.at += len(data)
        *whole, self.rest = (self.rest + data.decode('utf-8', 'replace')).split('\n')
        self.lines += [(now, line.strip('\r')) for line in whole]


def main():
    out, script = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'run.sh'
    scene = os.environ.get('SCENE', 'sensor')
    session = 'video.gdb' if scene == 'sensor' else f'video-{scene}.gdb'
    build = os.environ.setdefault('OUT', os.path.join(DEMO, 'build'))
    logs = {n: os.path.join(build, n + '.log' if n == 'guest' else n + '.txt') for n in ('guest', 'gdb')}
    for path in logs.values():
        if os.path.exists(path):
            os.remove(path)
    tails = {n: Tail(p) for n, p in logs.items()}
    run = subprocess.Popen(['bash', os.path.join(DEMO, script)], stdout=subprocess.PIPE, text=True,
                           env={**os.environ, 'SESSION': os.path.join(DEMO, session)})
    while run.poll() is None:
        for tail in tails.values():
            tail.look(time.time())
        time.sleep(0.02)
    text = run.stdout.read()
    if run.returncode:
        sys.exit(text + f'run failed: {run.returncode}')
    linux = [(t, s) for t, s in tails['guest'].lines if s.startswith('linux:') and not s.startswith('linux: edid')]
    first = next(i for i, (_, s) in enumerate(tails['gdb'].lines) if s.startswith('(gdb)'))
    gdb = [(t, s) for t, s in tails['gdb'].lines[first:] if scene != 'monitor' or ' in ?? ()' not in s]
    start = next(t for t, s in linux if s == 'linux: ready')
    panes = {n: [[round(max(t - start, 0), 2), s] for t, s in lines]
             for n, lines in (('linux', linux), ('gdb', gdb))}
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(panes, f, indent=1)
    print(text[text.index('\nsigrok, ') + 1:])
    print(f"{out}: {max(p[-1][0] for p in panes.values()):.1f} s")


if __name__ == '__main__':
    main()
