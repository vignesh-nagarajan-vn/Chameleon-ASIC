"""The line of the driver behind each byte that the device sends, from GDB's call
stack while the chip holds the bus. The debugger is the one of ../wire-to-code.

    python3 where.py [NAME...]          writes $B/where-NAME.json"""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from runs import B, HERE
from sweep import DRIVERS

W2C = os.path.join(HERE, '..', 'wire-to-code')
PORT = int(os.environ.get('PORT', 9960))


def ready(path, text, process):
    for _ in range(600):
        with open(path) as f:
            if text in f.read():
                return
        if process.poll() is not None:
            break
        time.sleep(0.1)
    raise RuntimeError('no "%s" in %s' % (text, path))


def where(task):
    n, name = task
    jtag, openocd, gdb = (str(PORT + 3 * n + i) for i in range(3))
    folder = os.path.join(B, 'where', name)
    os.makedirs(folder, exist_ok=True)
    logs = [os.path.join(folder, f) for f in ('bench.log', 'openocd.log', 'gdb.txt')]
    elf = os.path.join(B, name + '.elf')
    running = []
    try:
        with open(logs[0], 'w') as f:
            running.append(subprocess.Popen(
                [sys.executable, os.path.join(W2C, 'bench.py'), os.path.join(B, 'obj', 'Vw2c_top'),
                 os.path.join(folder, 'lines.txt'), jtag, openocd, gdb],
                env=dict(os.environ, DEVICE=name.split('-')[0]), stdout=f, stderr=f))
        ready(logs[0], 'bench: ready', running[0])
        with open(logs[1], 'w') as f:
            running.append(subprocess.Popen(
                [os.environ.get('OPENOCD', 'openocd'), '-c', 'set JTAG_PORT ' + jtag, '-c',
                 'set GDB_PORT ' + openocd, '-f', os.path.join(W2C, 'openocd.cfg')], stdout=f, stderr=f))
        ready(logs[1], 'for gdb connections', running[1])
        with open(logs[2], 'w') as f:
            subprocess.run(
                [os.environ.get('GDB', 'gdb-multiarch'), '-nx', '-q', '-ex', 'set architecture riscv:rv32',
                 '-ex', 'set tcp connect-timeout 30', '-ex', 'target extended-remote 127.0.0.1:' + gdb,
                 '-batch', '-x', os.path.join(HERE, 'where.gdb'), elf],
                stdout=f, stderr=f, timeout=1800)
    finally:
        for process in reversed(running):       # OpenOCD first
            process.terminate()
            process.wait()
    with open(logs[2]) as f:
        found = [json.loads(line[2:]) for line in f if line.startswith('@@')]
    found = [b for b in reversed(found) if b['kind'] == 'read']
    with open(os.path.join(B, 'where-%s.json' % name), 'w') as f:
        json.dump(found, f, indent=0)
    print('where: %d bytes of %s' % (len(found), name), flush=True)
    return name


if __name__ == '__main__':
    with ThreadPoolExecutor(int(os.environ.get('JOBS', os.cpu_count()))) as pool:
        list(pool.map(where, enumerate(sys.argv[1:] or DRIVERS)))
