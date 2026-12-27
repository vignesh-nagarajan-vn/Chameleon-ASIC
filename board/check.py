#!/usr/bin/env python3
"""The virtual board does what bringup/README.md says, word for word.

    python3 board/check.py [--quick] [--jobs 4] [--gates CIRCUIT] [--keep flash.bin]

1. The real mpremote copies the four files of step 1 to the board, through a serial port.
   After a soft reboot the board finds the chip.
2. The commands of step 2 and of step 4 are typed as they stand on the page. The self-test
   has to print a table of PASS and True, uart_loop two rows of PASS. examples/deeptest.py
   has to agree with all its checksums, and to find a wrong one.
3. The same with a broken pad, a broken pin or no project clock, one at a time. The rows
   that are named here have to fail, and only they. --quick leaves these out but one.

--gates puts a netlist of the chip in the place of the RTL (gates/README.md). Step 4 and the
strip are left out then: a lane or an engine is busy all the time, and gates are slow.
--keep saves the flash of the board after step 1.
Exit code 0 only if all of it is as expected.
"""
import argparse
import json
import os
import random
import re
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'tools')]
from serial_port import Port                                                             # noqa: E402

README = open(os.path.join(ROOT, 'bringup', 'README.md'), encoding='utf-8').read()
SHUTTLE = {'projects': [
    {'macro': 'tt_um_vignesh_nagarajan_vn_chameleon', 'address': 5, 'title': 'Chameleon', 'clock_hz': 10000000}]}
ROWS = ['HOST ID'] + ['UI%d -> UO%d' % (n % 5, n) for n in range(6)] \
    + [row % n for n in range(8) for row in ('UIO%d -> UO0', 'UI0 -> UIO%d', 'UIO%d pad loop')] \
    + ['engine %d + IRQ' % e for e in range(4)] + ['lane 0 loop', 'lane 1 loop', 'HOST_STATUS']


def pad(n):
    return {'UIO%d -> UO0' % n, 'UI0 -> UIO%d' % n, 'UIO%d pad loop' % n}


NO_PROJECT = "AttributeError: What is 'tt_um_vignesh_nagarajan_vn_chameleon'?"
STRIP = [0x002828, 0x141e00, 0x280000, 0x000028]          # the end of examples/strip.py: green, red, blue
BROKEN = {  # what is broken: the rows that have to fail
    'uio3=0': pad(3),
    'uio3=1': pad(3),
    'uio7=1': pad(7),
    'project.uo2=0': {'UI2 -> UO2'},
    'project.uo4=1': {'UI4 -> UO4'},
    'project.ui1=1': {'UI1 -> UO1'},
    'project.uo6=0': {'engine %d + IRQ' % e for e in range(4)},          # the IRQ pin
    'uo7=0': {'HOST ID'},                                       # MISO: the test stops at once
    'ui6=0': {'HOST ID'},                                       # SCK
    # The board reads the shuttle's name over these pins. Without it the project has no name,
    # and the commands of step 2 stop before the self-test.
    'uo2=0': NO_PROJECT,
    'ui1=1': NO_PROJECT,
}


def block(step):
    """The first Python block of a step of the page."""
    return re.search(r'^## %d\..*?```python\n(.*?)```' % step, README, re.S | re.M)[1]


def uart_code():
    """Step 4 goes "in place of the self-test call" of step 2."""
    head, call, _ = block(2).rsplit('\n', 2)
    assert 'selftest.run' in call
    return head + '\n' + block(4)


def table(text):
    """{row: True or False} of a printed table."""
    rows = re.findall(r'^(\S.*?) +(PASS|FAIL)\b', text, re.M)
    return {name: verdict == 'PASS' for name, verdict in rows}


def install(flash, more=()):
    """Step 1, with the real mpremote. The flash with the files is kept for the other runs."""
    with tempfile.TemporaryDirectory() as folder:
        shuttle = os.path.join(folder, 'virtual.json')
        with open(shuttle, 'w', encoding='utf-8') as f:
            json.dump(SHUTTLE, f)
        port = Port('--save', flash, *more)
        try:
            port.wait('>>> $')
            commands = re.findall(r'^mpremote (fs cp .*)$', README, re.M)
            assert len(commands) == 4
            for command in commands:
                port.mpremote(*command.split())
            # What a release of the firmware brings along once a shuttle exists: its list of projects.
            port.mpremote('fs', 'cp', shuttle, ':/shuttles/virtual.json')
            start = len(port.log)
            port.type('\x04')
            port.wait('>>> $', start=start)
            found = port.enter("print(tt.shuttle.find('chameleon'))")
            assert 'chameleon' in found, found
        finally:
            port.close()
    return 'step 1: four files copied, the board finds the chip'


def example(name):
    """A script of board/examples/, in place of the self-test call as well."""
    head, _, _ = block(2).rsplit('\n', 2)
    with open(os.path.join(HERE, 'examples', name + '.py'), encoding='utf-8') as f:
        return head + '\n' + f.read()


OTHER = random.Random(1).sample(range(256), 16)          # what stopbus.py puts on the wire instead of 21
GO = ('import time; time.sleep(5)', 'go(91)', 'read()', 'go()', 'clear()', 'read()',        # typed while its bus stands still
      'stop()', *(line for byte in OTHER for line in ('read()', 'go(%d)' % byte)))


def on_the_wires(path, scl, sda):
    """What sigrok's I2C decoder reads on two of the uio wires: a list of (address, bytes)"""
    from chameleon import oracle
    with open(path, encoding='utf-8') as f:
        levels = [int(line.split()[1]) for line in f]
    out = []
    for _, _, (kind, value) in oracle.decode('i2c', levels, 1000000, {'scl': scl, 'sda': sda}):
        if kind.startswith('ADDRESS'):
            out.append((kind.split()[1], value, []))
        elif kind.startswith('DATA'):
            out[-1][2].append(value)
    return out


def standstill(path):
    """The longest time that SCL of the controller was low, in s, after the bus was idle for the first time"""
    with open(path, encoding='utf-8') as f:
        rows = [tuple(map(float, line.split())) for line in f]
    idle = next(k for k, (_, levels) in enumerate(rows) if int(levels) & 3 == 3)
    return max(b[0] - a[0] for a, b in zip(rows[idle:], rows[idle + 1:]) if not int(a[1]) & 1) / 1e9


def one_wrong(code):
    """The first block of examples/deeptest.py, and the script with a wrong checksum for it,
    cut to three blocks."""
    m = re.search(r'\((\d+), 0x([0-9a-f]{8})\)', code)
    code = code[:m.start(2)] + '%08x' % (int(m[2], 16) ^ 1) + code[m.end(2):]
    return int(m[1]), code.replace('print(run(tt))', 'print(run(tt, SEEDS[:3]))')


def step(flash, broken=None, code=None, header=(), seconds=600, more=()):
    options = ['--flash', flash] + (['--stuck', broken] if broken else []) + list(header)
    with tempfile.TemporaryDirectory() as folder:
        report = os.path.join(folder, 'report.json')
        port = Port(*options, '--report', report)
        try:
            port.wait('>>> $', seconds)
            text = port.enter(code or block(2), seconds)
            for line in more:
                text += port.enter(line + '\n', seconds)
        finally:
            port.close()
        with open(report, encoding='utf-8') as f:
            times = json.load(f)
    return text, times


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--quick', action='store_true')
    p.add_argument('--jobs', type=int, default=os.cpu_count())
    p.add_argument('--gates')
    p.add_argument('--keep')
    a = p.parse_args()
    gates = ['--gates', a.gates] if a.gates else []
    bad = 0

    def say(ok, text):
        nonlocal bad
        bad += not ok
        print(('ok    ' if ok else 'WRONG ') + text, flush=True)

    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(a.jobs) as pool:
        flash = os.path.join(folder, 'flash.bin')
        start = time.time()
        say(True, install(flash, gates) + ' (%.0f s)' % (time.time() - start))
        if a.keep:
            shutil.copy(flash, a.keep)
        broken = ['uio3=0'] if a.quick else list(BROKEN)

        def begin(broken=None, code=None, header=(), more=()):
            return pool.submit(step, flash, broken, code, gates + list(header), 6000, more)
        runs = [begin(), None if gates else begin(None, uart_code())]
        runs += [begin(b) for b in broken]
        devices = [begin(None, example('thermometer'), ['--header', 'thermometer', '--celsius=-7.25']),
                   begin(None, example('thermometer')),
                   None if gates else begin(None, example('strip'), ['--header', 'strip'])]
        wires = os.path.join(folder, 'wires.txt')
        stopped = begin(None, example('stopbus'), ['--header', 'behind', '--celsius=21.5', '--wires', wires], GO)
        nobody = begin(None, example('stopbus'))
        deep = begin(None, example('deeptest').replace('print(run(tt))', 'print(run(tt, SEEDS[:1]))')   # gates are slow
                     if gates else example('deeptest'))
        first, changed = one_wrong(example('deeptest'))
        deep_wrong = None if gates else begin(None, changed)
        text, times = runs[0].result()
        rows = table(text)
        print(text)
        say(rows == dict.fromkeys(ROWS, True) and text.rstrip().endswith('True') and not times['contention'],
            'step 2: %d of %d rows PASS. %.1f s of the board took %.1f s, %d million project clocks'
            % (sum(rows.values()), len(ROWS), times['simulated'], times['real'], times['project_clocks'] / 1e6))
        if not gates:
            text, times = runs[1].result()
            print(text)
            say(table(text) == {'UART engine': True, 'UART lane': True} and text.rstrip().endswith('True'),
                'step 4: uart_loop')
        text, times = deep.result()
        done = re.search(r'^(\d+) of (\d+) blocks PASS', text, re.M)
        print(*re.findall(r'^FAIL .*$', text, re.M))
        many = 1 if gates else len(re.findall(r'\(\d+, 0x', example('deeptest')))
        say(done and int(done[1]) == int(done[2]) == many and text.rstrip().endswith('True') and not times['contention'],
            'deeptest: %s of %s blocks of random programs PASS. %.0f s of the board took %.0f s'
            % (*(done.groups() if done else ('?', '?')), times['simulated'], times['real']))
        if deep_wrong:
            text, _ = deep_wrong.result()
            say('2 of 3 blocks' in text and 'FAIL [%d]' % first in text and text.rstrip().endswith('False'),
                'deeptest: one wrong checksum is found, and no other')
        text, times = devices[0].result()
        say(text.count('-7.25 degrees') == 2 and times['header']['reads'] == 2 and not times['contention'],
            'header: the chip reads -7.25 degrees from a thermometer on I2C')
        text, _ = devices[1].result()
        say('degrees' not in text, 'header: without the thermometer there is no reading')
        text, times = stopped.result()
        said = re.findall(r'The controller reads (.*) degrees|stands (still)', text)
        say([a or b for a, b in said] == ['21.50', 'still', '91.50', 'still', '21.50', '21.50',
                                       *(x for b in OTHER for x in ('still', '%.2f' % (b + .5 - 256 * (b > 127))))] and not times['contention'],
            'stopbus: the bus stands still at the prompt, and go(91) changes the byte')
        try:
            upper, lower = on_the_wires(wires, 0, 1), on_the_wires(wires, 2, 3)
        except ImportError:
            say(not os.environ.get('CI'), 'stopbus: sigrok is not installed, so nobody else reads the two buses')
        else:
            def readings(first):
                return [x for b in first for x in (('WRITE', 0x48, [0]), ('READ', 0x48, [b, 0x80]))]
            held = standstill(wires)
            say(upper == readings([21, 91, 21, 21, *OTHER]) and lower == readings([21] * (4 + len(OTHER))) and 5 < held < 7,
                'stopbus: sigrok reads 21, 91, 21, 21 and 16 random bytes on the side of the controller, and 21 on the other. '
                'The clock was low for %.1f s while the prompt slept for 5' % held)
        text, _ = nobody.result()
        say(text.count('Nobody answers.') == 2 and 'degrees' not in text and 'prompt' not in text and 'stands' not in text,
            'stopbus: without the thermometer nobody answers, and nothing stops')
        if not gates:
            text, times = devices[2].result()
            found = times['header']
            say(found['lights'] == STRIP and found['frames'] > 100 and not found['odd'],
                'header: %d frames for four WS2812B, %d pulses outside the data sheet' % (found['frames'], found['odd']))
        for name, run in zip(broken, runs[2:]):
            text, _ = run.result()
            failed = {row for row, ok in table(text).items() if not ok}
            if BROKEN[name] == NO_PROJECT:
                say(NO_PROJECT[:28] in README, 'bringup/README.md says what that error means')
                say(NO_PROJECT in text and not table(text), '%s broken: the project is not found' % name)
                continue
            say(failed == BROKEN[name] and text.rstrip().endswith('False'),
                '%s broken: fails %s' % (name, ', '.join(sorted(failed)) or 'nothing'))
    return bad > 0


if __name__ == '__main__':
    sys.exit(main())
