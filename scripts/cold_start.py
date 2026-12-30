#!/usr/bin/env python3
"""Runs the commands of docs/running.md as they stand on the page, on a clean machine.

    python3 scripts/cold_start.py --list     the commands
    python3 scripts/cold_start.py            runs them one after another in one shell each block, and says which failed

`apt install` gets -y. The board that you borrow and the layout (6 hours) are left out, and so is the clone: the
workflow `cold start` has the files already. play.sh waits for a person at a prompt, so it gets one `quit`."""
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEFT_OUT = ('git clone', 'scripts/harden.sh', 'pi/all.sh')


def commands():
    text = (ROOT / 'docs/running.md').read_text()
    lines = [x.strip() for block in re.findall(r'```bash\n(.*?)```', text, re.S) for x in block.splitlines()]
    return [x for x in lines if x and not any(k in x for k in LEFT_OUT)]


def main():
    todo = commands()
    if '--list' in sys.argv:
        print('\n'.join(todo))
        return
    bad, before = [], 'cd "$1"'
    for line in todo:
        start = time.time()
        line = line.replace('apt install', 'apt install -y')
        if 'activate' in line:
            before += '\nsource ~/chameleon-venv/bin/activate'           # the shell of the reader stays open
        if 'play.sh' in line:
            line = 'echo quit | ' + line
        code = subprocess.run(['bash', '-c', f'{before}\n{line}', 'bash', str(ROOT)]).returncode
        print(f'== {"ok" if code == 0 else f"FAILED ({code})"}, {time.time() - start:.0f} s: {line}', flush=True)
        bad += [line] if code else []
    print(f'{len(todo) - len(bad)} of {len(todo)} commands work')
    for line in bad:
        print('::error::' + line)
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
