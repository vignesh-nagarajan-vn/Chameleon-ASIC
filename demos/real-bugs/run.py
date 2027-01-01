"""Lets GDB look for the wrong byte of each bug, on the simulated chip.

    python3 run.py [NAME...]         writes $B/NAME-before/ and $B/NAME-after/
    python3 run.py --back NAME       writes $B/NAME-back/
    python3 run.py --gdb FILE NAME   your own GDB commands on the driver before the fix,
                                     after `load`. Prints what GDB said. LIMIT (600)
                                     is the time in seconds

`before` is the driver in front of the fix, `after` is the control. Both get the
same program and the same breakpoint, which comes from bugs.toml.

JOBS (3) runs at once: the simulator and GDB depend on time.
"""

import os
import pathlib
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from fetch import HERE, bugs

W2C = HERE.parent / 'wire-to-code'
B = pathlib.Path(os.environ.get('B', HERE / 'build'))
PORT = int(os.environ.get('PORT', 9800))
WINDOW = 0xC0000000                 # the registers of the bus, for GDB: ../wire-to-code


def place(bug):
    device, register, index = bug['at']
    return '*(unsigned char *) 0x%08x' % (WINDOW + (device << 16 | register << 8 | index))


def find(bug, side):
    """The GDB session. A person types the same."""
    here = place(bug)
    right = [] if 'instead' in bug else [bug['right'], *bug.get('also', [])]
    wrong = ' && '.join(['%s != 0x%02x' % (here, value) for value in right] + ['$written()'])
    rows = ['set pagination off', 'set confirm off', 'set remotetimeout 120',
            'set trust-readonly-sections on',
            'directory %s:%s:%s:%s' % (HERE.parent.parent, B / 'src' / bug['name'] / side, B / 'zephyr-src', B),
            'source %s' % (HERE / 'stop.py'), 'set trace-commands on', 'load']
    if bug['from'] == 'call':
        rows += ['tbreak call', 'continue']
    return rows + ['awatch %s if %s' % (here, wrong), 'tbreak finished', 'continue', 'backtrace',
                   'set trace-commands off', 'report', 'finish-run', 'printf "started %d, prepared %d, returned %d\\n", started, prepared, returned']


def back(bug, side):
    """The other way round: stop where the wrong byte is read later, then go back to
    the write that put it there."""
    here = place(bug)
    rows = find(bug, side)
    rows = rows[:rows.index('load') + 1] + [
        'monitor record writes', 'rwatch %s if %s != 0x%02x' % (here, here, bug['right']), 'tbreak finished',
        'continue', 'backtrace', 'report', 'delete', 'watch ' + here, 'reverse-continue', 'monitor here', 'backtrace', 'report']
    extra = HERE / 'cases' / (bug['name'] + '.gdb')         # what a person looks at then
    return rows + (extra.read_text().splitlines() if extra.exists() else [])


def own_commands(file):
    def script(bug, side):
        rows = find(bug, side)
        rows = [row for row in rows[:rows.index('load') + 1] if not row.startswith('source')]
        return rows + pathlib.Path(file).read_text().splitlines()
    return script


def ready(path, text, process):
    for _ in range(600):
        if text in path.read_text():
            return
        if process.poll() is not None:
            break
        time.sleep(0.1)
    raise RuntimeError('no "%s" in %s' % (text, path))


def session(folder, elf, device, script, port, limit=900):
    """One GDB session with a bench and an OpenOCD of its own."""
    folder.mkdir(parents=True, exist_ok=True)
    commands, said = folder / 'find.gdb', folder / 'gdb.txt'
    commands.write_text('\n'.join(script) + '\n')
    logs = folder / 'bench.log', folder / 'openocd.log'
    jtag, openocd, gdb = (str(port + n) for n in range(3))
    running = []
    try:
        with open(logs[0], 'w') as f:
            running.append(subprocess.Popen(
                [sys.executable, str(W2C / 'bench.py'), str(B / 'obj/Vw2c_top'), str(folder / 'lines.txt'),
                 jtag, openocd, gdb], env=dict(os.environ, DEVICE=device, PROGRAM=str(elf)), stdout=f, stderr=f))
        ready(logs[0], 'bench: ready', running[0])
        with open(logs[1], 'w') as f:
            running.append(subprocess.Popen(
                [os.environ.get('OPENOCD', 'openocd'), '-c', 'set JTAG_PORT ' + jtag, '-c',
                 'set GDB_PORT ' + openocd, '-f', str(W2C / 'openocd.cfg')], stdout=f, stderr=f))
        ready(logs[1], 'for gdb connections', running[1])
        with open(said, 'w') as f:
            subprocess.run(
                [os.environ.get('GDB', 'gdb-multiarch'), '-nx', '-q', '-ex', 'set architecture riscv:rv32',
                 '-ex', 'set tcp connect-timeout 30', '-ex', 'target extended-remote 127.0.0.1:' + gdb,
                 '-batch', '-x', str(commands), str(elf)],
                stdout=f, stderr=subprocess.STDOUT, timeout=limit)
    finally:
        for process in reversed(running):       # OpenOCD first
            process.terminate()
            process.wait()


def one(task):
    n, bug, side = task
    name = '%s-%s' % (bug['name'], side)
    script, side = (back, 'before') if side == 'back' else (find, side)
    began = time.monotonic()
    try:
        session(B / name, B / ('%s-%s.elf' % (bug['name'], side)), bug['name'], script(bug, side), PORT + 3 * n)
    except (RuntimeError, subprocess.TimeoutExpired) as problem:
        print('run.py: %s: %s' % (name, problem), flush=True)
        return False
    print('run.py: %s, %.0f s' % (name, time.monotonic() - began), flush=True)
    return True


def main(names):
    if names[:1] == ['--gdb']:
        bug = next(bug for bug in bugs() if bug['name'] == names[2])
        folder = B / (bug['name'] + '-own')
        limit = int(os.environ.get('LIMIT', 600))
        try:
            session(folder, B / (bug['name'] + '-before.elf'), bug['name'], own_commands(names[1])(bug, 'before'), PORT, limit)
            ended = True
        except subprocess.TimeoutExpired:
            ended = False
        print((folder / 'gdb.txt').read_text())
        if not ended:
            print('run.py: stopped after %d s. Is there a `continue` that nothing stops? `tbreak finished` is the end of the program.' % limit)
        return ended
    sides = ('back',) if names[:1] == ['--back'] else ('before', 'after')
    names = [name for name in names if name != '--back']
    listed = bugs()
    if os.environ.get('SWAP'):          # plant.py: a list with the wrong expected byte
        for bug in listed:
            bug['right'], bug['wrong'] = bug['wrong'], bug['right']
    tasks = [(bug, side) for bug in listed for side in sides
             if (bug['name'] in names if names else (B / ('%s-before.elf' % bug['name'])).exists())]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', 3))) as pool:
        return all(list(pool.map(one, [(n, *task) for n, task in enumerate(tasks)])))


if __name__ == '__main__':
    sys.exit(not main(sys.argv[1:]))
