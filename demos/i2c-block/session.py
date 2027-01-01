"""One session: bench, OpenOCD and GDB, and what GDB said. Used by scenes.py and random/lines.py."""

import json
import os
import re
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.environ.get('B', os.path.join(HERE, 'build'))


def ready(log, text, process):
    for _ in range(1200):
        with open(log) as f:
            if text in f.read():
                return
        if process.poll() is not None:
            break
        time.sleep(.05)
    raise RuntimeError('no %r in %s' % (text, log))


def debug(folder, elf, script, port, *commands, let_go=False, limit=1800, bench_file='bench.py'):
    """Returns what GDB printed. Another bench than bench.py ends by itself. Without a script, somebody types."""
    os.makedirs(folder, exist_ok=True)
    logs = {name: open(os.path.join(folder, name + '.log'), 'w') for name in ('bench', 'openocd', 'gdb')}
    started = []

    def start(name, *command, **more):
        started.append(subprocess.Popen(command, cwd=folder, **{
            'stdout': logs[name], 'stderr': subprocess.STDOUT, 'stdin': subprocess.DEVNULL,
            'start_new_session': not script, **more}))      # Ctrl+C is for GDB only
        return started[-1]
    try:
        bench = start('bench', sys.executable, os.path.join(HERE, bench_file), os.path.join(BUILD, 'obj', 'Vw2c_top'),
                      'lines.txt', str(port), str(port + 1), str(port + 2), elf,
                      env=dict(os.environ, LET_GO='1' if let_go else ''))
        ready(logs['bench'].name, 'bench: ready', bench)
        openocd = start('openocd', os.environ.get('OPENOCD', 'openocd'), '-c', 'set JTAG_PORT %d' % port,
                        '-c', 'set GDB_PORT %d' % (port + 1), '-f', os.path.join(HERE, 'openocd.cfg'))
        ready(logs['openocd'].name, 'for gdb connections', openocd)
        arguments = [part for command in commands for part in ('-ex', command)]
        gdb = start('gdb', os.environ.get('GDB', 'gdb-multiarch'), '-nx', '-q', *(['-batch'] if script else []),
                    '-ex', 'set architecture riscv:rv32', '-ex', 'set tcp connect-timeout 30',
                    '-ex', 'target extended-remote 127.0.0.1:%d' % (port + 2), *arguments,
                    *(['-x', script] if script else []), elf,
                    **({} if script else dict(stdin=None, stdout=None, stderr=None, start_new_session=False)))
        gdb.wait(timeout=limit)
        if bench_file != 'bench.py':
            bench.wait(timeout=limit)
    finally:
        for process in reversed(started):       # OpenOCD goes before its adapter
            if process.poll() is None:
                process.send_signal(signal.SIGTERM)
                process.wait(20)
        for log in logs.values():
            log.close()
    with open(logs['gdb'].name) as f:
        return f.read()


def said(text):
    return [json.loads(row) for row in re.findall(r'@@(\{.*\})', text)]


def play():
    """A GDB prompt on the story of scenes.py."""
    for command in ['build.sh'], ['build.sh', 'app', 'sleep', os.path.join(BUILD, 'play'), 'programs/story.c',
                                  '-DEXTRA_CFLAGS=-gno-statement-frontiers']:
        subprocess.run(['bash', os.path.join(HERE, command[0]), *command[1:]], check=True)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    debug(os.path.join(BUILD, 'play'), os.path.join(BUILD, 'play', 'zephyr', 'zephyr.elf'), None,
          int(os.environ.get('PORT', 9580)), 'set pagination off', 'set $pc = __start', 'monitor record all',
          'watch *(unsigned char *) 0xc0500020', limit=None)


if __name__ == '__main__':
    play()
