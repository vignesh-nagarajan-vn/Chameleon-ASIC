"""Does rewind.py name the line that computed a byte?

    python3 demos/author/random/exam.py --seeds 1-100      rules: ../rules.md

For each seed:

  1. randomc.py makes a C program in which values travel before they are sent.
  2. It runs on this computer, where the C compiler itself notes the line that made each
     value (values.h). That is the truth.
  3. The same text is built for the microcontroller and runs on the simulated board. The
     chip passes the bus on and records it. Nothing stops the program.
  4. rewind.py gets the ELF file and what the chip recorded, and nothing else.

For each byte: the first step of the chain that makes a value (computed, a number, a table,
a first value, or read from the bus) has to be the true line. And for comparison: is the
true line anywhere on the call stack at the moment when the byte was sent?

The control: one byte that the program wrote is changed in the recording. Then the answer
has to be "I do not know", with the place of that byte.
"""

import argparse
import collections
import concurrent.futures
import json
import os
import pathlib
import random
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
AUTHOR = HERE.parent
sys.path[:0] = [str(HERE), str(AUTHOR)]
import listen   # noqa: E402
import randomc  # noqa: E402
import rewind   # noqa: E402

B = pathlib.Path(os.environ.get('B', AUTHOR / 'build'))
CROSS = os.environ.get('CROSS', 'riscv64-unknown-elf-')
LEVELS = '-O0', '-Og', '-Os', '-O2'
BYTES = 20, 90


def call(folder, *command):
    return subprocess.run([str(c) for c in command], cwd=folder, check=True, capture_output=True, text=True).stdout


def truth(folder, text, *options):
    """[(register, value, line that made it, line that sent it)] for each byte written."""
    (folder / 'app.c').write_text(text)
    call(folder, 'gcc', '-DHOST', *options, '-O1', '-w', '-I', HERE, 'app.c', HERE / 'host.c', '-o', 'host')
    return [tuple(map(int, row.split())) for row in call(folder, './host').splitlines()]


def draw(folder, seed, *options):
    for again in range(1000):
        name = '%d.%d' % (seed, again)
        rows = truth(folder, randomc.program(name), *options)
        if BYTES[0] <= len(rows) <= BYTES[1]:
            return name, rows


def build(folder, level, bus='i2c', out='program.elf'):
    if bus != 'i2c':
        call(folder, CROSS + 'gcc', '-march=rv32imc_zicsr', '-mabi=ilp32', level, '-g', '-gno-statement-frontiers', '-w', '-ffreestanding',
             '-nostdlib', '-I', HERE, '-DLISTEN', '-D' + bus.upper(), '-DBIT=%d' % listen.BIT, '-DHALF=%d' % listen.HALF,
             '-T', AUTHOR.parent / 'wrong-bytes/link.ld', '-Wl,--no-warn-rwx-segments', '-Wl,--wrap=main',
             AUTHOR.parent / 'wire-to-code/fw/start.S', 'app.c', HERE / 'end.c', HERE / 'wires.c', '-lgcc', '-o', out)
        return
    zephyr, demo = AUTHOR.parent / 'real-bugs/build/zephyr-src', AUTHOR.parent / 'wire-to-code'
    call(folder, CROSS + 'gcc', '-march=rv32imc_zicsr', '-mabi=ilp32', level, '-g', '-gno-statement-frontiers', '-w', '-ffreestanding',
         '-nostdlib', '-I', HERE, '-I', demo / 'zephyr/shim', '-I', zephyr / 'include',
         '-I', zephyr / 'lib/libc/minimal/include', '-I', zephyr / 'drivers/i2c', '-ffile-prefix-map=%s/=' % zephyr,
         '-DCONFIG_RISCV', '-DCONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC=60000000', '-DCONFIG_I2C_GPIO_CLOCK_STRETCHING',
         '-DCONFIG_I2C_GPIO_CLOCK_STRETCHING_TIMEOUT_US=2000000', '-T', AUTHOR.parent / 'wrong-bytes/link.ld',
         '-Wl,--no-warn-rwx-segments', '-Wl,--wrap=main', demo / 'fw/start.S', 'app.c', HERE / 'end.c', demo / 'zephyr/shim/board.c',
         zephyr / 'drivers/i2c/i2c_bitbang.c', '-lgcc', '-o', out)


def recording(bus):
    return 'trace.json' if bus == 'i2c' else 'heard.json'


def control(folder, elf, seed, bus):
    """Does rewind.py notice one changed byte, and where?"""
    if bus != 'i2c':
        found, r = json.loads((folder / recording(bus)).read_text()), random.Random('control %d' % seed)
        n = r.randrange(len(found['bytes']))
        found['bytes'][n] ^= r.randrange(1, 256)
        (folder / 'changed.json').write_text(json.dumps(found))
        again = rewind.Rewind(str(folder / elf), rewind.load(str(folder / 'changed.json')))
        return again.problem is not None and len(again.bus.sent) == n
    events = [list(row) for row in json.loads((folder / 'trace.json').read_text())]
    r = random.Random('control %d' % seed)
    n = r.choice([n for n, row in enumerate(events) if not row[1]])
    events[n][4] ^= r.randrange(1, 256)
    again = rewind.Rewind(str(folder / elf), [tuple(row) for row in events])
    return again.problem is not None and again.bus.passed == n


def run(task):
    seed, level, bus, second = task
    began, level = time.time(), level or LEVELS[seed % 4]
    folder = B / 'random' / ('%d%s%s' % (seed, level, '' if bus == 'i2c' else '-' + bus))
    folder.mkdir(parents=True, exist_ok=True)
    name, true = draw(folder, seed, *(() if bus == 'i2c' else ('-DLISTEN',)))
    result = dict(seed=seed, bus=bus, second=second, program=name, level=level, bytes=len(true), right=0, unknown=0, stack=0, elsewhere=0, wrong=[])
    try:
        build(folder, level, bus)
        if bus == 'i2c':
            call(folder, sys.executable, AUTHOR / 'record.py', B / 'obj/Vw2c_top', 'author', 'program.elf', folder)
        else:
            call(folder, sys.executable, HERE / 'listen.py', B / 'obj/Vw2c_top', bus, 'program.elf', folder)
        elf = 'program.elf'
        if second:                          # another build of the same text for the second run
            elf = 'second.elf'
            build(folder, second, bus, elf)
        again = rewind.Rewind(str(folder / elf), rewind.load(str(folder / recording(bus))))
        sent = [row for row in again.bytes() if row[1] == 'W']
        if bus != 'i2c':                    # two bytes for each value, the register first
            sent = sent[1::2]
        if again.problem is None and [row[5] for row in sent] != [row[1] for row in true]:
            result['error'] = 'the microcontroller sends other bytes than this computer'
            result['wrong'] = [['all', None, None]]
            return result
        for n, (register, value, line, sender) in enumerate(true):
            result['elsewhere'] += line != sender
            try:
                row = sent[n] if n < len(sent) else None
                if row is None:
                    raise rewind.Unknown(again.problem or 'the byte is not in the second run')
                stack = [place[:2] for place in again.stack(again.bus.sent[row[0]][1][0])]
                result['stack'] += ('app.c', line) in stack
                chain = again.chain(row[0])
            except rewind.Unknown as reason:
                result['unknown'] += 1
                result.setdefault('why', str(reason))
                continue
            first = next((step for step in chain if step.makes), None)
            # A table or a first value on the way counts with the line where it stands
            if first and (first.file, first.line) == ('app.c', line):
                result['right'] += 1
            else:
                result['wrong'].append([n, line, [str(step) for step in chain[:4]]])
        result['noticed'] = control(folder, elf, seed, bus)
    except subprocess.CalledProcessError as error:
        result['error'] = (error.stderr or str(error))[-300:]
        result['wrong'] = [['all', None, None]]
    result['seconds'] = round(time.time() - began, 1)
    (folder / 'result.json').write_text(json.dumps(result, indent=1))
    return result


def seeds(text):
    found = []
    for part in text.split(','):
        first, _, last = part.partition('-')
        found += range(int(first), int(last or first) + 1)
    return found


def table(results):
    """The table of the page, from the results alone."""
    rows = ['| Built with | Programs | Bytes | The line that computed it | I do not know | Wrong line | That line is on the call stack |',
            '|---|---|---|---|---|---|---|']
    for level in (*LEVELS, 'All'):
        some = [r for r in results if level in (r['level'], 'All')]
        t = collections.Counter()
        for r in some:
            t.update({k: r[k] for k in ('bytes', 'right', 'unknown', 'stack', 'elsewhere')})
        if some:
            b = '**' if level == 'All' else ''
            rows.append('| %s | %d | %d | %s%d of %d%s | %d | %d | %d |' % (
                level if level == 'All' else '`%s`' % level, len(some), t['bytes'], b, t['right'], t['bytes'], b, t['unknown'],
                t['bytes'] - t['right'] - t['unknown'], t['stack']))
    rows += ['', 'One changed byte in the recording was noticed in %d of %d programs, each time at its place.' % (
        sum(r.get('noticed', False) for r in results), len(results))]
    return '\n'.join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--seeds', type=seeds, default=seeds('1-100'))
    parser.add_argument('--level', choices=LEVELS)
    parser.add_argument('--second', choices=LEVELS, help='build the program again like this for the second run')
    parser.add_argument('--bus', choices=('i2c', 'spi', 'uart'), default='i2c')
    parser.add_argument('--jobs', type=int, default=os.cpu_count())
    parser.add_argument('--save', help='write all results to this file')
    parser.add_argument('--min', type=float, help='fail if fewer than this share of the lines is right')
    o = parser.parse_args()
    subprocess.run(['bash', str(AUTHOR / 'build.sh')], check=True)
    with concurrent.futures.ProcessPoolExecutor(o.jobs) as pool:
        results = []
        for r in pool.map(run, [(seed, o.level, o.bus, o.second) for seed in o.seeds]):
            results.append(r)
            print('seed %d %s: %d of %d right, %d unknown, %d on the call stack, %s s %s' % (
                r['seed'], r['level'], r['right'], r['bytes'], r['unknown'], r['stack'], r.get('seconds'), r.get('error', r.get('why', ''))), flush=True)
    print('\n' + table(results))
    if o.save:
        pathlib.Path(o.save).write_text(json.dumps(results, indent=1) + '\n')
    right, total = sum(r['right'] for r in results), sum(r['bytes'] for r in results)
    return any('error' in r for r in results) or o.min is not None and right < o.min * total


if __name__ == '__main__':
    sys.exit(main())
