"""run.sh has built the board. This builds your files, runs them, and asks for each byte who computed it."""

import argparse
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
AUTHOR, B = HERE.parent / 'author', HERE / 'build'
sys.path.insert(0, str(AUTHOR))
import record   # noqa: E402
import rewind   # noqa: E402

CROSS = os.environ.get('CROSS', 'riscv64-unknown-elf-')
OWN = 'bus.h', 'end.c'              # not your code


def build(files, level, out):
    zephyr, demo = AUTHOR.parent / 'real-bugs/build/zephyr-src', AUTHOR.parent / 'wire-to-code'
    folders = sorted({str(f.parent) for f in files})
    done = subprocess.run([str(c) for c in [
        CROSS + 'gcc', '-march=rv32imc_zicsr', '-mabi=ilp32', level, '-g', '-gno-statement-frontiers', '-Wall', '-ffreestanding', '-nostdlib', '-fno-builtin',
        '-I', HERE, *(a for f in folders for a in ('-I', f)), '-isystem', demo / 'zephyr/shim', '-isystem', zephyr / 'include',
        '-isystem', zephyr / 'lib/libc/minimal/include', '-isystem', zephyr / 'drivers/i2c', '-ffile-prefix-map=%s/=' % zephyr, *('-ffile-prefix-map=%s/=' % f for f in folders),
        '-DCONFIG_RISCV', '-DCONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC=60000000', '-DCONFIG_I2C_GPIO_CLOCK_STRETCHING',
        '-DCONFIG_I2C_GPIO_CLOCK_STRETCHING_TIMEOUT_US=2000000', '-T', AUTHOR.parent / 'wrong-bytes/link.ld', '-Wl,--no-warn-rwx-segments',
        '-Wl,--wrap=main', demo / 'fw/start.S', *files, HERE / 'end.c', demo / 'zephyr/shim/board.c', zephyr / 'drivers/i2c/i2c_bitbang.c',
        '-lgcc', '-o', out]], stderr=subprocess.PIPE, text=True)
    if done.returncode:
        keep = True                     # only what it says about your files, and not about Zephyr's headers
        for row in done.stderr.splitlines():
            if row[:1] not in ' ' and ':' in row:
                keep = 'error' in row or 'ld:' in row or any(f.name in row for f in files)
            if keep:
                print(row)
        sys.exit('Your file does not compile for the board. The messages of the compiler are above.')


def main():
    parser = argparse.ArgumentParser(description='Which line of C computed each byte on the wire?')
    parser.add_argument('files', nargs='*', type=pathlib.Path)
    parser.add_argument('--at', default='2F')
    parser.add_argument('--regs', default=None)
    parser.add_argument('--level', default='-O0')
    words = sys.argv[1:]                # `--level -Og`: argparse would take -Og for an option of its own
    words = [('--level=' + words[k + 1]) if w == '--level' and k + 1 < len(words) else w for k, w in enumerate(words) if k == 0 or words[k - 1] != '--level']
    o = parser.parse_args(words)
    files = [f.resolve() for f in o.files] or [HERE / 'example.c']
    if missing := [str(f) for f in files if not f.exists()]:
        sys.exit('There is no file ' + ', '.join(missing))
    regs = 'FE=5D' if o.regs is None and not o.files else o.regs or ''
    os.environ['YOURS'] = '%x %s' % (int(o.at, 16), regs.replace(',', ' '))
    B.mkdir(exist_ok=True)
    elf = B / 'yours.elf'
    build(files, o.level, elf)
    events, clocks = record.record(pathlib.Path(os.environ.get('B', AUTHOR / 'build')) / 'obj/Vw2c_top', 'yours', elf, B)
    print('\nThe chip sits between the processor and the device at 0x%02X. It saw %d bytes in %.1f ms.' % (int(o.at, 16), len(events), clocks / 60e3))
    if not events:
        sys.exit('No byte passed. Does app() run, and is the address right? An address that nobody answers to has no bytes after it.')
    again = rewind.Rewind(str(elf), rewind.load(str(B / 'trace.json')), plumbing=(*rewind.PLUMBING, *OWN))
    if again.problem:
        print('The program runs a second time on this computer, with the recorded bytes as its input. There it does something else:\n  %s' % again.problem)
        print('So I do not know who computed the bytes after that.')
    for place, way, device, register, index, value in again.bytes():
        where = 'register 0x%02X' % register + (', byte %d' % index if index else '')
        if way == 'R':
            print('\n0x%02X read from %s' % (value, where))
            continue
        print('\n0x%02X written to %s' % (value, where))
        try:
            for step in again.chain(place):
                print('    ' + str(step))
            if again.cut:
                print('    ... the way goes on, and I stop after %d steps' % rewind.STEPS)
        except rewind.Unknown as reason:
            print('    I do not know: %s' % reason)
    return bool(again.problem)


if __name__ == '__main__':
    sys.exit(main())
