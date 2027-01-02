"""Programs that I did not write, on the Pi's own controller. The plans `tools`, `python` and `kernel` of more.py.

Each question is the same: the chip stops at one byte on the wire, and the debugger has to say which line sent
it. The answer to compare with comes from somewhere else:

    i2c-tools    shim.c notes each ioctl() with its call stack, in a run of its own without a stop
    Python       pytruth.py runs the same script with the same smbus2 and a kernel made of paper
    Linux        the kernel's own trace (events/i2c, trigger `stacktrace`) during the same run"""

import asyncio
import glob
import json
import os
import random
import re
import subprocess
import sys
import time

import brief
import drivers
import pi
import spell
import steps
import who
from debug import ACORN, gdb, until

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK', '/tmp/chameleon-others')      # others.sh puts the programs there
I2C_TOOLS, SPY = WORK + '/i2c-tools-4.4', WORK + '/py-spy'
FRAMES = """python
import json, os
stack, frame = [], gdb.newest_frame()
while frame:
    at = frame.find_sal()
    stack.insert(0, [frame.name(), os.path.basename(at.symtab.filename) if at.symtab else None, at.line])
    frame = frame.older()
print('@@' + json.dumps(stack), flush=True)
end
"""


def fresh(wire):
    """The two devices as every run finds them. The EEPROM of the chip is never busy here, because i2c-tools and
    smbus2 do not ask again when a device does not answer."""
    wire.erase()
    ACORN.write(wire.memory.labels['busy'], [1])
    wire.sensor.registers.__init__()


async def stop(wire, command, address, before, look, **more):
    """Start `command`, and stop it at its byte number `before` (from 0) at this address."""
    loop, said = asyncio.get_running_loop(), []
    outside = gdb(wire.port, ['awatch *(unsigned char *) 0x%x' % address, 'ignore 1 %d' % before, 'continue', 'monitor here', 'monitor who',
                              'python __import__("time").sleep(60)'])
    program, row = None, {}
    try:
        async def read():
            while line := await loop.run_in_executor(None, outside.stdout.readline):
                said.append(line)
        asyncio.create_task(read())
        await until(lambda: wire.bus.watches and wire.bus.stub.running)
        program = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **more)
        find = lambda: re.search(r'process (\d+) \((.*)\), thread|no process|the kernel itself \((.*?)\), no', ''.join(said))     # noqa: E731
        await until(lambda: find() or program.poll() is not None)
        text, found = ''.join(said), find()
        if not found:
            raise RuntimeError('the program ended (%s) and GDB did not stop' % program.poll())
        kind, place, value = re.search(r'(read|write) 0x(\w+), (\d+)', text).groups()
        row = dict(kind=kind[0], address=int(place, 16), value=int(value), kernel=wire.kernel, pid=wire.pid, held=wire.stops[-1] if wire.stops else None)
        if found[3]:
            row['worker'] = found[3]
        elif found[1]:
            pid = int(found[1])
            row['mine'] = pid == program.pid
            began = time.monotonic()
            row['stack'] = await loop.run_in_executor(None, look, pid) if look else None
            row['looked'] = round(time.monotonic() - began, 3)
            wire.seen = True
    except Exception as e:
        row.update(error='%s: %s' % (type(e).__name__, e), text=''.join(said)[-300:])
    finally:
        outside.kill()
        outside.wait()
        wire.seen = True
        await until(lambda: not wire.bus.stub.writer)
        if program:
            try:
                await loop.run_in_executor(None, lambda: program.wait(20))
            except subprocess.TimeoutExpired:
                program.kill()
                row['error'] = 'the program did not end'
    return row


def score(row, entry):
    """Process, line, whole stack. A wrong byte is a miss in all three."""
    byte = all(row.get(k) == entry[k] for k in ('kind', 'address', 'value'))
    pid = bool(byte and row.get('mine'))
    stack = row.get('stack') or []
    return dict(pid=pid, line=bool(pid and stack and stack[-1] == entry['stack'][-1]), stack=bool(pid and stack == entry['stack']))


def choose(entries, r, most):
    """Some bytes of a run, each with how many at the same place come before it."""
    picks = sorted(r.sample(range(len(entries)), min(most, len(entries))))
    return [(entries[n], sum(e['address'] == entries[n]['address'] for e in entries[:n])) for n in picks]


async def questions(wire, rows, name, command, entries, r, most, look, say, **more):
    for entry, before in choose(entries, r, most):
        fresh(wire)
        got = await stop(wire, command, entry['address'], before, look, **more)
        row = dict(name=name, **score(got, entry), said=got, true=entry)
        rows.append(row)
        say(row)


# i2c-tools ---------------------------------------------------------------------------------------------
def commands(bus, count=60):
    """The list. Nobody picks from it afterwards."""
    r, out = random.Random('i2c-tools'), []
    byte = lambda: '0x%02x' % r.randrange(256)          # noqa: E731
    for _ in range(count):
        n = r.randrange(2, 7)
        page = '0x%02x' % (r.randrange(32) * 8 + r.randrange(9 - n))
        out.append(r.choice((
            lambda: ['i2cset', '-y', bus, '0x50', byte(), byte()],
            lambda: ['i2cset', '-y', bus, '0x50', byte(), byte(), 'b'],
            lambda: ['i2cset', '-y', '-r', bus, '0x50', byte(), byte(), 'b'],
            lambda: ['i2cset', '-y', '-m', '0x0f', bus, '0x50', byte(), byte(), 'b'],
            lambda: ['i2cset', '-y', bus, '0x48', str(r.randrange(2, 4)), '0x%04x' % r.randrange(65536), 'w'],
            lambda: ['i2cset', '-y', bus, '0x50', page, *(byte() for _ in range(n)), 'i'],
            lambda: ['i2cget', '-y', bus, '0x50', byte()],
            lambda: ['i2cget', '-y', bus, '0x50', byte(), 'c'],
            lambda: ['i2cget', '-y', bus, '0x48', str(r.randrange(1, 4)), 'w'],
            lambda: ['i2cget', '-y', bus, '0x50', byte(), 'i', str(n)],
            lambda: ['i2ctransfer', '-y', bus, 'w1@0x50', byte(), 'r%d' % n],
            lambda: ['i2ctransfer', '-y', bus, 'w%d@0x50' % (n + 1), page, *(byte() for _ in range(n))],
            # Not to two devices in one call: the driver of this controller says EINVAL
            lambda: ['i2ctransfer', '-y', bus, 'w1@0x48', '1', 'r2', 'w3', str(r.randrange(2, 4)), byte(), byte(), 'w1', '3', 'r2'],
            lambda: ['i2cdump', '-y', '-r', '0x10-0x%02x' % r.randrange(0x18, 0x40), bus, '0x50', 'b'],
            lambda: ['i2cdump', '-y', bus, '0x50', 'i'],
            lambda: ['i2cdump', '-y', bus, '0x50', 'c'],
        ))())
    return out


def called(path, tool):
    """The notes of shim.c as data bytes with a stack."""
    places, out, stack, sent, answers = spell.Places(), [], None, [], []

    def end():
        if stack is not None:
            out.extend(dict(kind=k, address=a, value=v, stack=stack) for k, a, v in places.call(sent, answers))
    with open(path) as f:
        for row in f:
            what, *words = row.split()
            if what == 'call':
                end()
                sent, answers = [], []
                text = pi.sh('addr2line', '-f', '-i', '-e', tool, *('0x' + w for w in words[1:])).splitlines()
                stack = [[function, os.path.basename(place.split(':')[0]), int(re.match(r'\d+', place.rsplit(':', 1)[1])[0])]
                         for function, place in zip(text[::2], text[1::2]) if not place.startswith('??')][::-1]
            elif what == 'message':
                address, read, data = int(words[0]), int(words[1]), b'' if words[2] == '-' else bytes.fromhex(words[2])
                sent.append((address, bool(read), len(data) if read else data))
                if read:
                    answers.append(data)
            else:
                address, read, command, size = map(int, words[:4])
                data = b'' if words[4] == '-' else bytes.fromhex(words[4])
                data = data[1:1 + data[0]] if size in spell.BLOCKS else data
                sent = spell.messages(address, bool(read), command, size, data)
                answers = [data[:m[2]] for m in sent if m[1]]
    end()
    return out


def inside(pid):
    """A second GDB looks into the frozen process."""
    with open(pi.BUILD + '/frames.gdb', 'w') as f:
        f.write(FRAMES)
    text = subprocess.run(['gdb-multiarch', '-nx', '-q', '-batch', '-p', str(pid), '-x', pi.BUILD + '/frames.gdb'],
                          capture_output=True, text=True, timeout=30).stdout
    found = json.loads(re.search(r'@@(\[.*\])', text)[1])
    return [f for f in found if f[1] and (f[1].startswith(('i2c', 'smbus', 'util')) and f[1].endswith('.c'))]


async def tools(say, count):
    loop, rows = asyncio.get_running_loop(), []
    async with brief.Brief() as wire:
        for n, words in enumerate(commands(str(steps.BUS))[:count]):
            tool, notes = '%s/tools/%s' % (I2C_TOOLS, words[0]), '%s/shim-%d.txt' % (pi.BUILD, n)
            fresh(wire)
            env = dict(os.environ, LD_PRELOAD=WORK + '/shim.so', SHIM=notes)
            await loop.run_in_executor(None, lambda: subprocess.run([tool, *words[1:]], env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30))
            entries = called(notes, tool) if os.path.exists(notes) else []
            assert all(e['stack'] for e in entries), 'shim.c noted no line of %s' % words
            await questions(wire, rows, ' '.join(words), [tool, *words[1:]], entries, random.Random('tool %d' % n), 4, inside, say)
    return rows


# Python --------------------------------------------------------------------------------------------------
def script(seed):
    """The script of a seed, and which line sends which byte of it. One with fewer than 10 or more than 80 bytes
    is drawn again, before the chip sees it."""
    import randompy
    for again in range(100):
        path = '%s/py-%d.py' % (pi.BUILD, seed)
        with open(path, 'w') as f:
            f.write(randompy.script(seed * 1000 + again, steps.BUS))
        got = subprocess.run([sys.executable, HERE + '/pytruth.py', path], env=dict(os.environ, PYTHONPATH=WORK + '/smbus2'),
                             capture_output=True, text=True, timeout=60)
        assert got.returncode == 0, got.stderr[-300:]
        entries = [json.loads(row) for row in got.stdout.splitlines()]
        if 10 <= len(entries) <= 80:
            return path, entries


def spy(path):
    def look(pid):
        """py-spy reads the frames of the interpreter out of the frozen process. It does not stop it."""
        text = subprocess.run([SPY, 'dump', '--json', '--nonblocking', '--pid', str(pid)], capture_output=True, text=True, timeout=30).stdout
        return [[f['name'], f['line']] for f in reversed(json.loads(text)[0]['frames']) if f['filename'] == path]
    return look


async def python(say, seeds):
    rows = []
    async with brief.Brief() as wire:
        for seed in seeds:
            path, entries = script(seed)
            await questions(wire, rows, seed, [sys.executable, path], entries, random.Random('python %d' % seed), 5, spy(path), say,
                            env=dict(os.environ, PYTHONPATH=WORK + '/smbus2'))
    return rows


# Linux's own drivers ---------------------------------------------------------------------------------------
TRACE = '/sys/kernel/tracing/'


class Trace:
    """The kernel writes down each I2C message with the functions that led to it."""

    def __enter__(self):
        for e in 'i2c_read', 'i2c_write':
            drivers.write(TRACE + 'events/i2c/%s/trigger' % e, 'stacktrace')
            drivers.write(TRACE + 'events/i2c/%s/enable' % e, '1')
        drivers.write(TRACE + 'trace', '')
        return self

    def __exit__(self, *_):
        for e in 'i2c_read', 'i2c_write':
            drivers.write(TRACE + 'events/i2c/%s/enable' % e, '0')
            drivers.write(TRACE + 'events/i2c/%s/trigger' % e, '!stacktrace')

    def who(self, kind, address, text=None):
        """[(process, pid, functions)] of the messages to this device on this bus."""
        out, rows = [], (text or brief.text(TRACE + 'trace')).splitlines()
        for n, row in enumerate(rows):
            m = re.match(r'\s*(.+)-(\d+)\s+\[.*i2c_(read|write): i2c-(\d+) #\d+ a=0*([0-9a-f]+) ', row)
            if m and m[3][0] == kind and int(m[4]) == steps.BUS and int(m[5], 16) == address:
                calls = []
                for more in rows[n + 1:]:
                    if c := re.match(r'\s*=> (\w[\w.]*)', more):
                        calls.append(c[1])
                    elif 'stack trace' not in more:
                        break
                out.append((m[1].strip(), int(m[2]), calls))
        return out


def kernel_cases():
    """(name, driver, registers of the device, command in its folder, direction, address, driver's function).
    The function is the one that the sources of Linux 6.12 show for it."""
    warm = lambda: drivers.Thermometer({0: 21 << 8, 1: 0, 2: 75 << 8, 3: 80 << 8})       # noqa: E731
    return [
        ('read the temperature', 'lm75', 0x48, warm, 'cat hwmon/hwmon*/temp1_input', 'r', 0x480000),
        ('set the upper limit', 'lm75', 0x48, warm, 'for f in hwmon/hwmon*/temp1_max; do echo 64000 > $f; done', 'w', 0x480300),
        ('set the lower limit', 'lm75', 0x48, warm, 'for f in hwmon/hwmon*/temp1_max_hyst; do echo 31000 > $f; done', 'w', 0x480200),
        ('read an EEPROM', '24c02', 0x50, None, 'cat eeprom', 'r', 0x500017),
        ('write an EEPROM', '24c02', 0x50, None, 'printf abcdefgh | dd of=eeprom bs=8 seek=2 conv=notrunc', 'w', 0x500012),
        ('read a clock', 'ds1307', 0x48, drivers.Clock, 'cat rtc/rtc*/time', 'r', 0x480002),
        ('ask a clock for the date', 'ds1307', 0x48, drivers.Clock, 'cat rtc/rtc*/date', 'r', 0x480005),
    ]


async def kernel(say, rounds):
    loop, rows = asyncio.get_running_loop(), []
    drivers.BUS = steps.BUS
    async with brief.Brief() as wire:
        await steps.quiet(wire)
        for k in range(rounds):
            for name, part, device, registers, command, kind, address in kernel_cases():
                fresh(wire)
                usual = wire.sensor.registers
                if registers:
                    wire.sensor.registers = registers()
                row = dict(name=name, part=part, round=k)
                bound = drivers.Device(part, device)
                try:
                    folder = await loop.run_in_executor(None, bound.__enter__)
                    await asyncio.sleep(0.3)
                    with Trace() as trace:
                        got = await stop(wire, ['/bin/sh', '-c', 'cd %s; exec 2>&1; %s' % (folder, command)], address, 0, None)
                        said = brief.text(TRACE + 'trace')
                    true = trace.who(kind, device, said)
                    row.update(said=got, driver=bound.driver, true=[dict(process=p, pid=i, functions=f) for p, i, f in true][:3])
                    # The trace has every message. Ours is the one whose process is named, or the worker's
                    row['functions'] = bool(got.get('kernel')) and any(path(f) == path(got['kernel']) for _, i, f in true if i == got['pid'])
                    row['asker'] = bool(row['functions'] and 'worker' not in got)
                except Exception as e:
                    row['error'] = '%s: %s' % (type(e).__name__, e)
                finally:
                    try:
                        await loop.run_in_executor(None, bound.__exit__)
                    except OSError as e:
                        row['left'] = str(e)
                    wire.sensor.registers = usual
                rows.append(row)
                say(row)
    return rows


def path(functions):
    """From the I2C core outwards to the system call, or to the thread of the kernel."""
    return functions[functions.index('__i2c_transfer'):] if '__i2c_transfer' in functions else functions
