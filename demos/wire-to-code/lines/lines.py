"""Does GDB name the right line of C for every byte on the bus?

    python3 demos/wire-to-code/lines/lines.py --seeds 1-100

For each seed:

  1. randomc.py makes a random C program. It uses Zephyr's I2C calls.
  2. The program runs on this computer against host.h. There the C compiler says
     on which line each call stands. That is the truth. No chip and no debugger.
  3. The same text is built with Zephyr's driver and runs on the microcontroller
     of the demo, under GDB, with the chip on the bus and on the JTAG port.
  4. Every data byte is compared: direction, address, value, a counter in the
     program's memory, and the line that made the call. That is a byte traced to
     the right line. The whole call stack, function by function, is a second
     number. sigrok has to read the same bytes from the recorded lines.

A run that breaks off counts its missing bytes as wrong. An optimizing compiler
may turn a last call into a jump, and merge or split functions. Then the call stack
is not the one of the source, and a line can be lost. --plain tells it not to. The seed also picks how the compiler optimizes: -O0,
-Og, -Os or -O2, the four settings that Zephyr offers.
"""

import argparse
import concurrent.futures
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.dirname(HERE)
sys.path[:0] = [HERE, DEMO]
import export   # noqa: E402
import randomc  # noqa: E402

BUILD = os.environ.get('B', os.path.join(DEMO, 'build'))
CROSS = os.environ.get('CROSS', 'riscv64-unknown-elf-')
BYTES = 20, 60                          # data bytes of one program, at least and at most
FILES = 'app.c', 'parts.c', 'parts.h'
LEVELS = '-O0', '-Og', '-Os', '-O2'


def write(folder, files):
    os.makedirs(folder, exist_ok=True)
    for name, text in files.items():
        with open(os.path.join(folder, name), 'w') as f:
            f.write(text)


def call(folder, *command, **more):
    return subprocess.run(command, cwd=folder, check=True, capture_output=True, text=True, **more).stdout


def truth(folder, seed):
    """What this computer says: one entry for each data byte."""
    host = os.path.join(folder, 'host')
    write(host, randomc.sources(seed, True))
    for stub in 'zephyr/kernel.h', 'zephyr/drivers/i2c.h':
        os.makedirs(os.path.dirname(os.path.join(host, stub)), exist_ok=True)
        open(os.path.join(host, stub), 'w').close()
    call(host, 'gcc', '-O1', '-w', '-I.', '-I' + HERE, '-include', 'host.h',
         'app.c', 'parts.c', os.path.join(HERE, 'host.c'), '-o', 'program')
    entries = []
    for row in call(host, './program', timeout=10).splitlines():
        kind, address, value, calls, *stack = row.split()
        entries.append(dict(kind=kind, address=int(address, 16), value=int(value),
                            calls=int(calls), stack=stack))
    return entries


def draw(folder, seed, size=BYTES):
    """The program of a seed. One with too few or too many bytes is drawn again,
    before the chip sees it."""
    for again in range(1000):
        name = '%d.%d' % (seed, again)
        entries = truth(folder, name)
        if size[0] <= len(entries) <= size[1]:
            write(folder, randomc.sources(name, False))
            return name, entries


# Debug information only: the machine code stays the same. GCC marks some of its line
# entries as no statement. GDB skips those and takes an older, wrong line.
LINES = '-gno-statement-frontiers'
# These keep every call of the source. Above all, an optimized function whose last act
# is a call jumps there, and then no register and no memory holds its own line.
PLAIN = '-fno-optimize-sibling-calls', '-fno-partial-inlining', '-fno-ipa-cp', '-fno-ipa-icf'


def compile_for_target(folder, level, plain=False):
    zephyr = os.path.join(BUILD, 'zephyr-src')
    shim = os.path.join(DEMO, 'zephyr', 'shim')
    call(folder, CROSS + 'gcc', '-march=rv32imc_zicsr', '-mabi=ilp32', level, *(PLAIN if plain else ()), '-g', LINES, '-w',
         '-ffreestanding', '-nostdlib', '-I' + shim, *('-I' + os.path.join(zephyr, d) for d in (
             'include', 'lib/libc/minimal/include', 'drivers/i2c')),
         '-ffile-prefix-map=%s/=' % zephyr, '-DCONFIG_RISCV', '-DCONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC=60000000',
         '-DCONFIG_I2C_GPIO_CLOCK_STRETCHING', '-DCONFIG_I2C_GPIO_CLOCK_STRETCHING_TIMEOUT_US=2000000',
         '-T', os.path.join(DEMO, 'fw', 'link.ld'), '-Wl,--no-warn-rwx-segments', '-Wl,--wrap=main',
         os.path.join(DEMO, 'fw', 'start.S'), 'app.c', 'parts.c', os.path.join(HERE, 'end.c'),
         os.path.join(shim, 'board.c'), os.path.join(zephyr, 'drivers/i2c/i2c_bitbang.c'), '-lgcc', '-o', 'program.elf')


def ready(log, text, process):
    for _ in range(600):
        with open(log) as f:
            if text in f.read():
                return
        if process.poll() is not None:
            break
        time.sleep(.05)
    raise RuntimeError('no %r in %s' % (text, log))


def debug(folder, port, live, back):
    """One session of GDB. Returns what it said."""
    logs = {name: open(os.path.join(folder, name + '.log'), 'w') for name in ('bench', 'openocd', 'gdb')}
    started = []

    def start(name, *command):
        started.append(subprocess.Popen(command, cwd=folder, stdout=logs[name], stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL))
        return started[-1]
    try:
        bench = start('bench', sys.executable, os.path.join(DEMO, 'bench.py'), os.path.join(BUILD, 'obj', 'Vw2c_top'),
                      'lines.txt', str(port), str(port + 1), str(port + 2))
        ready(logs['bench'].name, 'bench: ready', bench)
        openocd = start('openocd', os.environ.get('OPENOCD', 'openocd'), '-c', 'set JTAG_PORT %d' % port,
                        '-c', 'set GDB_PORT %d' % (port + 1), '-f', os.path.join(DEMO, 'openocd.cfg'))
        ready(logs['openocd'].name, 'for gdb connections', openocd)
        gdb = start('gdb', os.environ.get('GDB', 'gdb-multiarch'), '-nx', '-q', '-batch',
                    '-ex', 'set architecture riscv:rv32', '-ex', 'set tcp connect-timeout 30',
                    '-ex', 'target extended-remote 127.0.0.1:%d' % (port + 2),
                    '-ex', 'set $live = 0x%x' % (0xC0000000 + live), '-ex', 'set $back = 0x%x' % (0xC0000000 + back),
                    '-x', os.path.join(HERE, 'lines.gdb'), 'program.elf')
        gdb.wait(timeout=3600)          # a loaded machine is slow, not wrong
    finally:
        for process in reversed(started):       # OpenOCD goes before its adapter
            if process.poll() is None:
                process.send_signal(signal.SIGTERM)
                process.wait(20)
        for log in logs.values():
            log.close()
    with open(logs['gdb'].name) as f:
        return [json.loads(row) for row in re.findall(r'@@(\{.*\})', f.read())]    # GDB may not end its line


def sigrok(folder):
    """The data bytes on the wire."""
    with open(os.path.join(folder, 'lines.txt')) as f:
        changes = [tuple(map(int, row.split())) for row in f if re.fullmatch(r'\d+ \d+\n', row)]
    return [part[3] for part in export.wire(changes)[1] if part[2] == 'data']


def program_part(stack):
    return [frame for frame in stack if frame.split(':')[1] in FILES]


def same(said, true, stack=True):
    """Is it this byte, with this line, and with this whole call stack?"""
    calls = program_part(said['stack'])
    return all(said[key] == true[key] for key in true if key != 'stack') \
        and (calls == true['stack'] if stack else calls[-1:] == true['stack'][-1:])


def run(seed, port, level, plain=False, size=BYTES):
    began, level = time.time(), level or LEVELS[seed % 4]
    folder = os.path.join(BUILD, 'lines', '%d%s%s%s' % (
        seed, level, '-plain' if plain else '', '' if size == BYTES else '-short'))
    shutil.rmtree(folder, ignore_errors=True)
    name, true = draw(folder, seed, size)
    result = dict(seed=seed, program=name, level=level, bytes=len(true), line=0, stack=0, wrong=[], stops=0,
                  lines=len({entry['stack'][-1] for entry in true}))
    pick = random.Random(name)
    live, back = (pick.choice(true)['address'] for _ in range(2))
    try:
        compile_for_target(folder, level, plain)
        said = debug(folder, port, live, back)
        if sigrok(folder) != [entry['value'] for entry in true]:
            result['error'] = 'sigrok reads other bytes than the program sends'
    except Exception as error:
        said, result['error'] = [], '%s: %s' % (type(error).__name__, getattr(error, 'stderr', None) or error)
    at = {s['byte']: s for s in said if s['what'] == 'byte'}
    for number, entry in enumerate(true, 1):
        mine = at.get(number)
        result['line'] += bool(mine and same(mine, entry, stack=False))
        result['stack'] += bool(mine and same(mine, entry))
        if not mine or not same(mine, entry):
            result['wrong'].append([number, mine, entry])
    if len(at) > len(true):
        result['error'] = 'GDB has %d bytes, the program sends %d' % (len(at), len(true))
    first = next(n for n, e in enumerate(true, 1) if e['address'] == live)
    last = max(n for n, e in enumerate(true, 1) if e['address'] == back)
    for what, number in ('live', first), ('back', last):
        s = next((s for s in said if s['what'] == what), None)
        if s and s['byte'] == number and same(s, true[number - 1], stack=False):
            result['stops'] += 1
        else:
            result['wrong'].append([what, s, true[number - 1]])
    result['seconds'] = round(time.time() - began, 1)
    with open(os.path.join(folder, 'result.json'), 'w') as f:
        json.dump(result, f, indent=1)
    return result


def seeds(text):
    found = []
    for part in text.split(','):
        first, _, last = part.partition('-')
        found += range(int(first), int(last or first) + 1)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--seeds', type=seeds, default=seeds('1-100'), help='such as 1-100 or 5,15')
    parser.add_argument('--short', action='store_true', help='programs with 10 to 14 bytes, seeds 1 to 4')
    parser.add_argument('--level', choices=LEVELS, help='how the compiler optimizes; the seed decides if not given')
    parser.add_argument('--plain', action='store_true', help='tell the compiler to keep every call')
    parser.add_argument('--jobs', type=int, default=os.cpu_count())
    parser.add_argument('--port', type=int, default=9400)
    options = parser.parse_args()
    if options.short:
        options.seeds = seeds('1-4')
    size = (10, 14) if options.short else BYTES
    subprocess.run(['bash', os.path.join(DEMO, 'build.sh')], check=True)
    ports, began = threading.local(), time.time()
    free = [options.port + 3 * k for k in range(options.jobs)]

    def one(seed):
        if not hasattr(ports, 'mine'):
            ports.mine = free.pop()
        r = run(seed, ports.mine, options.level, options.plain, size)
        print('seed %d %s: %d of %d lines, %d stacks, %d of 2 stops, %s s%s' % (
            seed, r['level'], r['line'], r['bytes'], r['stack'], r['stops'], r['seconds'], '  ' + r['error'] if 'error' in r else ''), flush=True)
        return r
    with concurrent.futures.ThreadPoolExecutor(options.jobs) as pool:
        results = list(pool.map(one, options.seeds))
    total = {key: sum(r[key] for r in results) for key in ('bytes', 'line', 'stack', 'stops', 'lines')}
    print('\n%(line)d of %(bytes)d bytes traced to the right line' % total, end='')
    print(', in %d programs with %d lines that use the bus' % (len(results), total['lines']))
    print('%(stack)d of %(bytes)d with the whole call stack of the source' % total)
    for level in LEVELS:
        some = [r for r in results if r['level'] == level]
        if some:
            print('  %s: %d programs, lines %d of %d, call stacks %d' % (level, len(some), *(
                sum(r[key] for r in some) for key in ('line', 'bytes', 'stack'))))
    print('%d of %d stops on a breakpoint at the right byte and line' % (total['stops'], 2 * len(results)))
    print('%d s on %d cores' % (time.time() - began, options.jobs))
    failed = [r['seed'] for r in results if r['line'] < r['bytes'] or r['stops'] < 2 or 'error' in r
              or r['stack'] < r['bytes'] and (r['level'] in LEVELS[:2] or options.plain)]
    if failed:
        print('FAIL: seeds %s' % ', '.join(map(str, failed)))
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
