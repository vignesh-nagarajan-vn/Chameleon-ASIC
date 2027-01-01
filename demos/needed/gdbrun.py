"""One session of a reader: gdb.sh calls this. It lies next to the board, outside of the reader's folder."""

import os
import pathlib
import subprocess
import sys
import types

KIT = pathlib.Path(__file__).resolve().parent
LIMIT, MOST = 1200, 6                   # seconds, and sessions

# ../real-bugs/run.py starts the board, OpenOCD and GDB. It asks its fetch.py for two names
sys.modules['fetch'] = types.SimpleNamespace(HERE=KIT / 'demos/real-bugs', bugs=lambda: [])
sys.path.insert(0, str(KIT / 'demos/real-bugs'))
import run  # noqa: E402

run.B = KIT


def main(reader, case, port, file):
    reader, kept = pathlib.Path(reader), pathlib.Path(reader) / 'sessions'
    kept.mkdir(exist_ok=True)
    number = len(list(kept.glob('*.gdb'))) + 1
    if number > MOST:
        print('gdb.sh: you had your %d sessions.' % MOST)
        return 1
    own = pathlib.Path(file).read_text()
    (kept / ('%d.gdb' % number)).write_text(own)
    folder = KIT / 'runs' / ('%s-%d' % (reader.name, number))
    script = ['set pagination off', 'set confirm off', 'set remotetimeout 120', 'set trust-readonly-sections on', 'set listsize 20',
              'directory %s' % reader, 'load', 'set trace-commands on', *own.splitlines()]
    late = False
    os.chdir(reader)                            # GDB looks for the source there
    try:
        run.session(folder, KIT / case / 'program.elf', case, script, int(port), LIMIT)
    except subprocess.TimeoutExpired:
        late = True
    except RuntimeError as problem:             # the session never began, so it does not count
        (kept / ('%d.gdb' % number)).rename(kept / ('broken-%d' % number))
        print('gdb.sh: the board did not start: %s. This session does not count. Try again.' % problem)
        return 1
    said = (folder / 'gdb.txt').read_text(errors='replace')
    said = '\n'.join(row for row in said.split('\n') if not row.startswith(('warning', 'Loading', 'Transfer', 'Start address')))
    if late:
        said += '\ngdb.sh: stopped after %d s. Is there a `continue` that nothing stops? `tbreak finished` is the end of the program.' % LIMIT
    said += '\ngdb.sh: session %d of %d' % (number, MOST)
    (kept / ('%d.txt' % number)).write_text(said + '\n')
    print(said)
    return 0


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
