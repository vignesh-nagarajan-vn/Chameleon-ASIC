"""The digital bench: the chip's RTL wired to parts and software it did not come with.

    python3 scripts/bench.py                 # what is on the bench
    python3 scripts/bench.py sensor          # wire it up and run it
    python3 scripts/bench.py all             # every setup, one after the other
    python3 scripts/bench.py --page          # write docs/bench.md

SETUPS below is the wiring: which part sits on which pins, and who wrote it.
A run ends with PASS or FAIL. Its transcript, its logs, the commit and the
versions of the outside programs go to .bench/<time>-<setup>/. The demos do
the work; this script starts them and keeps the record.
"""
import argparse
import datetime
import glob
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, 'docs', 'bench.md')
OUT = os.path.join(ROOT, '.bench')
OURS, OUTSIDE = 'ours', 'outside'
HARNESS = 'demos/breakpoints/build/obj/Vtt_um_vignesh_nagarajan_vn_chameleon'
QEMU = ['qemu-system-x86_64', 'busybox', 'zstd', 'cpio', 'verilator']
SPI = ('ui[7:5], uo[7]', 'Host SPI master: loads the programs', OURS)

# name: what happens, the command, its environment, the programs it needs, the
# logs it leaves, the parts as (pins, part, whose), the judge.
SETUPS = {
    'sensor': dict(
        does='GDB stops an I2C read of a temperature sensor and changes 21 to 91',
        run='demos/breakpoints/run.sh', needs=QEMU + ['gdb'],
        logs=['demos/breakpoints/build/*.log', 'demos/breakpoints/build/*.txt'],
        parts=[('uio[1:0]', 'I2C controller, fed by a Linux guest over virtio', OURS),
               ('uio[3:2]', 'LM75 sensor and 24C02 EEPROM', OURS), SPI],
        judge="Linux's `lm75` and `at24` drivers, GDB, sigrok"),
    'reverse': dict(
        does='A value on the bus is wrong. GDB runs the bus backwards to the write that did it',
        run='demos/breakpoints/run.sh', env={'SCENE': 'reverse'}, needs=QEMU + ['gdb'],
        logs=['demos/breakpoints/build/*.log', 'demos/breakpoints/build/*.txt'],
        parts=[('uio[1:0]', 'I2C controller, fed by a Linux guest over virtio', OURS),
               ('uio[3:2]', 'LM75 sensor and 24C02 EEPROM', OURS), SPI],
        judge='Linux, GDB, sigrok'),
    'monitor': dict(
        does='GDB renames a monitor while Linux reads its description over I2C',
        run='demos/breakpoints/run.sh', env={'SCENE': 'monitor'}, needs=QEMU + ['gdb'],
        logs=['demos/breakpoints/build/*.log', 'demos/breakpoints/build/*.txt'],
        parts=[('uio[1:0]', "Linux's bit-banging `i2c-parport` driver, through a parallel port", OUTSIDE),
               ('uio[3:2]', "The monitor on QEMU's `ati-vga` graphics card", OUTSIDE), SPI],
        judge='Linux, GDB, sigrok, the checksum in the data'),
    'patience': dict(
        does='The same driver meets a stop that lasts longer than it waits',
        run='demos/breakpoints/run.sh', env={'SCENE': 'patience'}, needs=QEMU + ['gdb'],
        logs=['demos/breakpoints/build/*.log', 'demos/breakpoints/build/*.txt'],
        parts=[('uio[1:0]', "Linux's bit-banging `i2c-parport` driver, through a parallel port", OUTSIDE),
               ('uio[3:2]', 'LM75 sensor and 24C02 EEPROM', OURS), SPI],
        judge='Linux, GDB, sigrok'),
    'serial': dict(
        does='GDB stops `rm -rf /data` on a serial line and makes it `ls -rl /data`',
        run='demos/serial-break/run.sh', needs=QEMU + ['gdb'],
        logs=['demos/serial-break/build/*/*.log', 'demos/serial-break/build/*/*.txt'],
        parts=[('ui[0], uo[2:1], ui[3]', 'UART of the laptop, a Linux guest, 1 % fast', OURS),
               ('ui[2:1], uo[0], uo[3]', 'UART of the server, a Linux guest, 1 % slow', OURS), SPI],
        judge='The files on the server, GDB, sigrok'),
    'enter': dict(
        does='GDB holds the Enter key of a USB keyboard and makes it Ctrl+C',
        run='demos/usb-break/run.sh', needs=QEMU + ['gdb'],
        logs=['demos/usb-break/build/*/*.log', 'demos/usb-break/build/*/*.txt'],
        parts=[('uio[1:0]', "USB host port, fed by QEMU's UHCI controller over usbredir", OURS),
               ('uio[3:2]', "QEMU's USB keyboard (`usb-kbd`), in a second QEMU", OUTSIDE), SPI],
        judge="The files in the guest, Linux's screen, GDB, sigrok"),
    'keyboard': dict(
        does='Linux finds a USB keyboard, which is the chip, and reads what it types',
        run='demos/usb/qemu/run.sh', needs=QEMU, path=['tools', 'demos/usb'],
        logs=['demos/usb/qemu/out/*'],
        parts=[('uio[1:0]', "USB host port, fed by QEMU's UHCI controller over usbredir", OURS), SPI],
        judge="Linux's USB and HID drivers"),
    'ping': dict(
        does='Linux pings the chip over 10BASE-T',
        run='demos/ping/run.sh', needs=['ping', 'ip', 'verilator'],
        logs=['demos/ping/build/*.log', 'demos/ping/build/*.pcap'],
        parts=[('ui[0], uo[1:0]', 'Ethernet cable to a Linux network device', OURS), SPI],
        judge="Linux's network stack and `ping`"),
    'jtag': dict(
        does='GDB debugs a RISC-V core, and the chip makes every JTAG clock',
        run='demos/jtag-gdb/run.sh',
        needs=['openocd', 'gdb-multiarch', 'riscv64-unknown-elf-gcc', 'verilator', 'bc'],
        logs=['demos/jtag-gdb/build/*.log'],
        parts=[('uo[2:0], ui[3]', 'Hazard3, a RISC-V core with its own debug module', OUTSIDE), SPI],
        judge='OpenOCD, GDB'),
    'code': dict(
        does='A byte on the bus is wrong. GDB shows the line of C that is reading it, and the one that wrote it, '
             'also through the I2C driver of Zephyr',
        run='demos/wire-to-code/run.sh',
        needs=['openocd', 'gdb-multiarch', 'riscv64-unknown-elf-gcc', 'verilator', 'git'],
        logs=['demos/wire-to-code/build/*/*.log', 'demos/wire-to-code/build/*/*.txt'],
        parts=[('uio[1:0], uo[2:0], ui[3]', 'Hazard3, a RISC-V core with its own debug module, in a small '
                'microcontroller of ours', OUTSIDE),
               ('uio[1:0]', "Zephyr's I2C driver on that core, unchanged, in five of the nine scenes. The "
                'program above it and the shim below it are ours', OUTSIDE),
               ('uio[3:2]', 'LM75 sensor and 24C02 EEPROM', OURS), SPI],
        judge='GDB, sigrok'),
    'lines': dict(
        does='Random C programs on the same board. GDB has to name the line behind every byte on the bus',
        run='demos/wire-to-code/lines/lines.py', args=['--short'],
        needs=['openocd', 'gdb-multiarch', 'riscv64-unknown-elf-gcc', 'verilator', 'git'],
        logs=['demos/wire-to-code/build/lines/*-short/*.*'],
        parts=[('uio[1:0], uo[2:0], ui[3]', 'Hazard3, a RISC-V core with its own debug module, in a small '
                'microcontroller of ours', OUTSIDE),
               ('uio[1:0]', "Zephyr's I2C driver on that core, unchanged. The generator of the programs above it "
                'and the shim below it are ours', OUTSIDE),
               ('uio[3:2]', 'LM75 sensor and 24C02 EEPROM', OURS), SPI],
        judge='The C compiler of this computer, which writes down the true lines, and sigrok'),
    'wires': dict(
        does='The sensor setup without Linux and GDB, on slow, noisy and spiky wires',
        run='demos/breakpoints/wires.py', args=['--check', HARNESS], needs=['verilator'], logs=[],
        parts=[('uio[1:0]', 'I2C controller', OURS),
               ('uio[3:2]', 'LM75 sensor and 24C02 EEPROM', OURS), SPI],
        judge='The values both sides receive ([bad wires](bad-wires.md))'),
}

HEAD = '''# The Digital Bench

Generated by `python3 scripts/bench.py --page`. Do not edit.

There is no chip yet and no hardware on a desk. The bench is a program: the
chip's RTL runs in Verilator, and other programs sit on its pins. This page
says what is wired to what, who wrote each part, and what such a bench cannot
show.

```bash
python3 scripts/bench.py            # the list below
python3 scripts/bench.py sensor     # one setup; ends with PASS or FAIL
```

Each run leaves a folder in `.bench/` with the transcript, the logs, the commit
and the versions of the outside programs. The `demos` workflow runs the same
setups on GitHub.

## Setups

| Setup | What happens | Who judges |
|---|---|---|
'''
WIRING = '''
## Wiring

"Outside" means that nobody wrote the part for this project. A part of ours is
a model, so it can share a misreading with the firmware. `monitor` is the setup
where both ends of the bus are outside. The wires between the parts are always
ours.

| Setup | Chip pins | Part | Whose |
|---|---|---|---|
'''
TAIL = '''
## What a simulated bench does not show

- **That the silicon works.** The chip here is its RTL, the source of the
  layout. Gate-level runs and timing reports cover the step to the layout
  ([evidence](evidence.md)). Nothing covers the step to a real chip.
- **Voltages.** Lines are 0 or 1. Only `wires` has slow edges and noise, from a
  simple model with one threshold. Drive strength, ground bounce and cables are
  missing.
- **Real time.** The simulation is slower than the chip. An outside program that
  watches a wall clock sees a slow device, and guest time does not follow chip
  time. So a timeout that Linux would hit on a desk may not show here. The
  `patience` setup measures one of them.
- **Real parts.** Our sensor, EEPROM and UARTs follow the data sheets and
  specifications. Parts on a desk have quirks that no document lists.
- **Compliance.** Working with Linux is not passing the USB or Ethernet
  electrical tests.

For the day a chip arrives there is a [self-test](../bringup/README.md).
'''


def page():
    text = HEAD
    for name, s in SETUPS.items():
        text += f"| [`{name}`](../{os.path.dirname(s['run'])}) | {s['does']} | {s['judge']} |\n"
    text += WIRING
    for name, s in SETUPS.items():
        for pins, part, whose in s['parts'][:-1]:
            text += f'| `{name}` | `{pins}` | {part} | {whose} |\n'
    text += f'| all | `{SPI[0]}` | {SPI[1]} | {SPI[2]} |\n'
    return text + TAIL


def first_line(*command):
    try:
        out = subprocess.run(command, capture_output=True, text=True, timeout=20, cwd=ROOT)
        return (out.stdout or out.stderr).strip().split('\n')[0]
    except (OSError, subprocess.TimeoutExpired):
        return 'not found'


def launcher(setup):
    """run.sh, or run-local.sh where QEMU is unpacked and not installed."""
    local = os.path.join(ROOT, os.path.dirname(setup['run']), 'run-local.sh')
    unpacked = os.environ.get('G5_QEMU', os.path.expanduser('~/asic/g5-qemu'))
    if 'qemu-system-x86_64' in setup['needs'] and not shutil.which('qemu-system-x86_64') \
            and os.path.isdir(unpacked) and os.path.exists(local):
        return local, {'qemu-system-x86_64', 'busybox', 'cpio'}
    return os.path.join(ROOT, setup['run']), set()


def run(name):
    s = SETUPS[name]
    script, unpacked = launcher(s)
    missing = [p for p in s['needs'] if p not in unpacked and not shutil.which(p)]
    if missing:
        print(f"{name}: SKIPPED, not installed: {', '.join(missing)}")
        return None
    if name == 'wires' and not os.path.exists(os.path.join(ROOT, HARNESS)):
        print('wires: SKIPPED, run the sensor setup first: it builds the simulator')
        return None
    started = datetime.datetime.now()
    folder = os.path.join(OUT, started.strftime('%Y%m%d-%H%M%S-') + name)
    os.makedirs(folder)
    env = dict(os.environ, **s.get('env', {}))
    env.setdefault('PYTHON', sys.executable)
    if 'path' in s:
        env['PYTHONPATH'] = os.pathsep.join(os.path.join(ROOT, p) for p in s['path'])
    command = [sys.executable if script.endswith('.py') else 'bash', script, *s.get('args', [])]
    print(f"== {name}: {s['does']}", flush=True)
    begin = time.time()
    with open(os.path.join(folder, 'transcript.txt'), 'w', encoding='utf-8') as log:
        job = subprocess.Popen(command, cwd=ROOT, env=env, text=True, errors='replace',
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for line in job.stdout:
            print(line, end='', flush=True)
            log.write(line)
        code = job.wait()
    for pattern in s['logs']:
        for path in glob.glob(os.path.join(ROOT, pattern)):
            # Logs of an earlier run in the same place are not of this one.
            if os.path.isfile(path) and os.path.getmtime(path) >= begin:
                keep = os.path.relpath(path, os.path.join(ROOT, os.path.dirname(s['run'])))
                keep = keep.replace(os.sep, '-')
                shutil.copy(path, os.path.join(folder, keep))
    record = {
        'setup': name, 'result': 'PASS' if code == 0 else 'FAIL', 'exit': code,
        'started': started.isoformat(timespec='seconds'), 'seconds': round(time.time() - begin),
        'commit': first_line('git', 'rev-parse', 'HEAD'),
        'changed_files': len(subprocess.run(['git', 'status', '--porcelain'], cwd=ROOT, text=True,
                                            capture_output=True).stdout.splitlines()),
        'parts': [dict(zip(('pins', 'part', 'whose'), p)) for p in s['parts']],
        'judge': s['judge'],
        'versions': {p: 'unpacked by run-local.sh' if p in unpacked else
                     first_line(p, '-V' if p in ('ping', 'ip') else '--version')
                     for p in s['needs']},
    }
    with open(os.path.join(folder, 'run.json'), 'w', encoding='utf-8') as f:
        json.dump(record, f, indent=2)
    print(f"{name}: {record['result']} after {record['seconds']} s, "
          f"logs in {os.path.relpath(folder, ROOT)}")
    return code == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('setup', nargs='*', help='names from the list, or all')
    ap.add_argument('--page', action='store_true', help='write docs/bench.md')
    ap.add_argument('--check', action='store_true', help='fail if docs/bench.md is stale')
    a = ap.parse_args()
    if a.check:
        with open(PAGE, encoding='utf-8') as f:
            if f.read() != page():
                sys.exit('docs/bench.md is stale: run python3 scripts/bench.py --page')
        return
    if a.page:
        with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
            f.write(page())
        print('wrote docs/bench.md')
        return
    if not a.setup:
        for name, s in SETUPS.items():
            print(f"{name:9} {s['does']}")
        print('\npython3 scripts/bench.py NAME runs one, all runs every one')
        return
    names = list(SETUPS) if a.setup == ['all'] else a.setup
    for name in names:
        if name not in SETUPS:
            sys.exit(f"no setup '{name}'; there are: {', '.join(SETUPS)}")
    results = [run(name) for name in names]
    if len(names) > 1:
        print('\n' + '\n'.join(f"{n:9} {({True: 'PASS', False: 'FAIL', None: 'SKIPPED'})[r]}"
                               for n, r in zip(names, results)))
    # A setup that did not run has shown nothing.
    sys.exit(0 if all(results) else 1)


if __name__ == '__main__':
    main()
