"""Lets GDB look for the wrong byte of each bug, on the simulated chip.

    python3 run.py [NAME...]         writes $B/NAME-before/ and $B/NAME-after/

`before` is the driver in front of the fix, `after` is the control. Both get the
same program and the same breakpoint, which comes from bugs.toml.

JOBS (3) runs at once: the simulator and GDB depend on time.
"""

import os
import pathlib
import subprocess
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
W2C = HERE.parent / 'wire-to-code'
B = pathlib.Path(os.environ.get('B', HERE / 'build'))
PORT = int(os.environ.get('PORT', 9800))
WINDOW = 0xC0000000                 # the registers of the bus, for GDB: ../wire-to-code


def bugs():
    return tomllib.loads((HERE / 'bugs.toml').read_text())['bug']


def place(bug):
    device, register, index = bug['at']
    return '*(unsigned char *) 0x%08x' % (WINDOW + (device << 16 | register << 8 | index))


def find(bug, side):
    """The GDB session. A person types the same."""
    here = place(bug)
    wrong = ' && '.join('%s != 0x%02x' % (here, value) for value in [bug['right'], *bug.get('also', [])])
    rows = ['set pagination off', 'set confirm off', 'set remotetimeout 120',
            'set trust-readonly-sections on',
            'directory %s:%s:%s:%s' % (HERE.parent.parent, B / 'src' / bug['name'] / side, B / 'zephyr-src', B),
            'source %s' % (HERE / 'stop.py'), 'set trace-commands on', 'load']
    if bug['from'] == 'call':
        rows += ['tbreak call', 'continue']
    return rows + ['awatch %s if %s && $written()' % (here, wrong), 'tbreak finished', 'continue', 'backtrace',
                   'set trace-commands off', 'report', 'finish-run', 'printf "started %d, prepared %d, returned %d\\n", started, prepared, returned']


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
                 jtag, openocd, gdb], env=dict(os.environ, DEVICE=device), stdout=f, stderr=f))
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
    began = time.monotonic()
    try:
        session(B / name, B / (name + '.elf'), bug['name'], find(bug, side), PORT + 3 * n)
    except (RuntimeError, subprocess.TimeoutExpired) as problem:
        print('run.py: %s: %s' % (name, problem), flush=True)
        return False
    print('run.py: %s, %.0f s' % (name, time.monotonic() - began), flush=True)
    return True


def main(names):
    tasks = [(bug, side) for bug in bugs() for side in ('before', 'after')
             if (bug['name'] in names if names else (B / ('%s-before.elf' % bug['name'])).exists())]
    with ThreadPoolExecutor(int(os.environ.get('JOBS', 3))) as pool:
        return all(list(pool.map(one, [(n, *task) for n, task in enumerate(tasks)])))


if __name__ == '__main__':
    sys.exit(not main(sys.argv[1:]))
