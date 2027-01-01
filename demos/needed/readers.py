"""The folders of the readers, and what each of them is told.

    python3 readers.py FOLDER [CASE...]     FOLDER lies outside of this repository

After build.sh. Writes FOLDER/board (the simulated board and the debugger, without anything about
the cases but their programs) and, for each case, two folders for each group:

    FOLDER/CASE-source-1     TASK.md and src/
    FOLDER/CASE-tool-1       the same, and gdb.sh

The prompt for a reader is the file TASK.md, and nothing else. Its last message goes into answer.txt of its folder.
"""

import os
import pathlib
import shutil
import sys
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
B = pathlib.Path(os.environ.get('B', HERE / 'build'))
READERS, FIRST_PORT = 2, 9400
PARTS = ['demos/breakpoints/*.py', 'demos/wire-to-code/bench.py', 'demos/wire-to-code/debugger.py', 'demos/wire-to-code/openocd.cfg',
         'demos/author/*.py', 'demos/real-bugs/run.py', 'tools/chameleon/**/*.py', 'programs/i2c_break/*.cham', 'programs/jtag/*.cham']
GDB = '''#!/bin/bash
[ -f "$1" ] || { echo "gdb.sh COMMANDS_FILE"; exit 1; }
exec python3 %s/gdbrun.py "$(dirname "$(realpath "$0")")" %s %d "$1"
'''


def task(case, group):
    text = (HERE / 'task.md').read_text()
    for word, value in ('DEVICE', case['device']), ('SYMPTOM', case['symptom']), ('HOW', (HERE / ('how-%s.md' % group)).read_text().strip()):
        assert text.count(word) == 1, word
        text = text.replace(word, value)
    return text


def main(folder, *names):
    folder = pathlib.Path(folder).resolve()
    if folder.is_relative_to(ROOT):
        raise SystemExit('readers.py: this folder is inside of the repository')
    board = folder / 'board'
    for pattern in PARTS:
        for file in ROOT.glob(pattern):
            place = board / file.relative_to(ROOT)
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(file, place)
    (board / 'obj').mkdir(exist_ok=True)
    shutil.copy(B / 'obj/Vw2c_top', board / 'obj')
    shutil.copy(HERE / 'gdbrun.py', board)
    port = FIRST_PORT
    for case in tomllib.loads((HERE / 'cases.toml').read_text())['case']:
        name = case['name']
        (board / name).mkdir(exist_ok=True)
        shutil.copy(B / name / 'program.elf', board / name)
        for n in range(1, READERS + 1):
            for group in 'source', 'tool':
                if names and name not in names:
                    continue
                reader = folder / ('%s-%s-%d' % (name, group, n))
                shutil.copytree(B / name / 'src', reader / 'src')       # fails if it is there: one try
                (reader / 'TASK.md').write_text(task(case, group))
                if group == 'tool':
                    (reader / 'gdb.sh').write_text(GDB % (board, name, port))
                    (reader / 'gdb.sh').chmod(0o755)
                print(reader)
            port += 3


if __name__ == '__main__':
    main(*sys.argv[1:]) if len(sys.argv) > 1 else sys.exit(__doc__)
