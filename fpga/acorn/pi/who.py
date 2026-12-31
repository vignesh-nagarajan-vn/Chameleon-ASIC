"""From a byte on a real wire to the line of C that sent it.

    sudo python3 who.py SEED...            random C programs, five bytes of each (HOW=2 for two)
    sudo KEEP=1 python3 who.py SEED...     the same, and the compiler keeps every call of the source
    sudo python3 who.py thermostat         the story: who broke the limit?

The programs run on the Linux of the Raspberry Pi and use its I2C driver. The chip is in the
middle of the bus. One GDB is on the bus (demos/breakpoints). It stops at a byte, and the chip
holds the clock line. Linux waits inside the program's call. `monitor who` finds the process that
waits, and a second GDB attaches to it. Then the byte may go on, and the call returns into the
debugger. So its call stack is the one that sent this byte.

Which line is right is not asked from the chip or from GDB: a second build of the same program
says it, where the C compiler writes down the line of each call (demos/wire-to-code/lines).
Two other programs read a thermometer on the same bus all the time, and are not to blame."""

import asyncio
import concurrent.futures
import glob
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import time
import types

import drivers
from acorn import MHZ, ROOT, uio
from chameleon import wirebreak
from debug import ACORN, BREAKPOINTS, bench, gdb, until

HERE = os.path.dirname(os.path.abspath(__file__))
C = os.path.join(HERE, 'lines')
sys.path.insert(0, os.path.join(ROOT, 'demos', 'wire-to-code', 'lines'))
sys.modules['export'] = types.SimpleNamespace()     # it reads waves with sigrok, which is not needed here
import lines  # noqa: E402

BUILD = '/tmp/chameleon-lines'
DEVICE = '/dev/i2c-22'
DEBUG = 'DEBUG' in os.environ
# KEEP=1: the compiler keeps every call of the source. PLAIN of lines.py stops it from turning a last
# call into a jump. -fno-crossjumping stops it from joining two equal calls in two branches into one,
# as -Os and -O2 may do. After that one instruction stands for two lines, and nothing says which.
KEEP = (*lines.PLAIN, '-fno-crossjumping') if 'KEEP' in os.environ else ()
OVERLAY = """/dts-v1/; /plugin/;
/ { compatible = "brcm,bcm2712";
  fragment@0 { target-path = "/"; __overlay__ {
    chameleon-i2c { compatible = "i2c-gpio"; reg = <22>; #address-cells = <1>; #size-cells = <0>;
      scl-gpios = <&gpio 3 6>; sda-gpios = <&gpio 4 6>; i2c-gpio,delay-us = <5>; i2c-gpio,timeout-ms = <10000>;
    }; }; }; };
"""
STACK = """python
import json, os
stack, frame = [], gdb.newest_frame()
while frame:
    at = frame.find_sal()
    file = at.symtab.filename if at.symtab else '?'
    stack.insert(0, '%s:%s:%d' % (frame.name(), os.path.basename(file), at.line))
    frame = frame.older()
print('@@' + json.dumps(dict(stack=stack, calls=int(gdb.parse_and_eval('calls')))), flush=True)
end
"""


class Sensor:
    """The registers of an LM75, two bytes each, as demos/wire-to-code/lines/host.c has them."""

    def __init__(self):
        self.registers, self.pointer, self.k = [[21, 0], [0, 0], [75, 0], [80, 0]], 0, 0

    def point(self, pointer):
        self.pointer, self.k = pointer & 3, 0

    def begin(self):
        self.k = 0

    def get(self):
        self.k += 1
        return self.registers[self.pointer][self.k - 1 & 1]

    def put(self, value):
        self.registers[self.pointer][self.k & 1] = value
        self.k += 1


def users():
    """The processes that have the bus open."""
    found = []
    for link in glob.glob('/proc/[0-9]*/fd/*'):
        try:
            if os.readlink(link) == DEVICE:
                found.append(int(link.split('/')[2]))
        except OSError:
            pass
    return sorted(set(found))


def state(pid, name):
    try:
        with open('/proc/%d/%s' % (pid, name)) as f:
            return f.read()
    except OSError:
        return ''


def owner():
    """The process inside the transfer that the chip holds. Linux's driver looks at the clock line
    again and again, so this process runs. Any other one waits for the bus, or sleeps."""
    for _ in range(200):
        rows = [[pid for pid in users() if state(pid, 'syscall').startswith('running')] for _ in range(4)]
        if len(rows[0]) == 1 and all(row == rows[0] for row in rows):
            return rows[0][0]
        time.sleep(0.002)


class Wire:
    """The chip in the middle, an EEPROM and a thermometer behind it, and a GDB server."""

    async def __aenter__(self):
        module = bench(BREAKPOINTS, 'i2c_bench')

        class Byte(module.Byte):
            """An EEPROM writes inside a page of 8 bytes, as in demos/wire-to-code/bench.py."""

            def __init__(self, device, read, register, index, value, clock):
                if device == 0x50 and not read and register is not None:
                    register = (register - index & -8 | register & 7) & 0xFF
                super().__init__(device, read, register, index, value, clock)
        module.Byte = Byte

        class Bus(module.Bus):
            every = wraps = False

            def set_watches(self, wanted):
                """The chip looks for the address it counted to. A write that wraps in a page gets to
                the watched one by another way, so the chip stops at each byte and the host looks."""
                self.wraps = any(not read and address >> 16 == 0x50 for address, read in wanted)
                self.step(self.every)
                return super().set_watches(wanted)

            def step(self, on):
                self.every = on
                super().step(on or self.wraps)

            def monitor(self, command):
                if command != 'who':
                    return super().monitor(command)
                pid = self.pending and owner()
                if not pid:
                    return 'no process is inside a transfer\n'
                asyncio.get_running_loop().create_task(self.let_go(pid))
                return 'process %d (%s). The byte goes on when a debugger has attached.\n' % (pid, state(pid, 'comm').strip())

            async def let_go(self, pid):
                await until(lambda: not re.search(r'TracerPid:\t0\n', state(pid, 'status')))
                self.stub.running = True
                self.step(False)
                self.release()
        ACORN.clear()
        ACORN.ask('level ff80')
        ACORN.ask('tie 3')
        self.bus = Bus(None, None)
        program = self.bus.program
        if 'ONE' not in os.environ:             # ONE=1: one register pointer for the bus, as in the first run
            for address, words in wirebreak.positions(program, program.base + len(program.words) + 6):
                ACORN.write(address, words)
        ACORN.next = 416
        inner = uio(6), uio(7)
        self.memory = ACORN.load(1, 'eeprom24xx/eeprom24xx.cham', 1, outs=inner, ins=inner, open_drain=inner, room=256,
                                 out_right=False, in_right=False, out_base=1, in_base=1)
        self.erase()
        ACORN.start(1)
        self.sensor = drivers.Target(ACORN, 0x48, Sensor(), engine=2, pins=(uio(4), uio(5)))
        drivers.bus_wires(ACORN)
        with open('/tmp/chameleon-bus.dts', 'w') as f:
            f.write(OVERLAY)
        drivers.sh('dtc', '-q', '-@', '-I', 'dts', '-O', 'dtb', '-o', '/tmp/chameleon-bus.dtbo', '/tmp/chameleon-bus.dts')
        drivers.sh('modprobe', 'i2c-dev')
        self.server = await asyncio.start_server(self.bus.stub.serve, '127.0.0.1', 0)
        self.port = self.server.sockets[0].getsockname()[1]
        self.pump = asyncio.create_task(self.live())
        self.overlay = drivers.Overlay('/tmp/chameleon-bus.dtbo')      # Linux moves the wires already here
        await asyncio.get_running_loop().run_in_executor(None, self.overlay.__enter__)
        await until(lambda: os.path.exists(DEVICE))
        self.others = [subprocess.Popen([os.path.join(BUILD, 'thermometer')]) for _ in range(2)]
        return self

    async def __aexit__(self, *_):
        loop = asyncio.get_running_loop()
        for p in self.others:           # the chip still answers, so their last transfer ends
            p.kill()
            await loop.run_in_executor(None, p.wait)
        await loop.run_in_executor(None, self.overlay.__exit__)
        self.pump.cancel()
        self.server.close()
        ACORN.ask('map fffff')

    def erase(self, data=()):
        ACORN.write(self.memory.labels['mem'], [v << 24 for v in bytes(data).ljust(256, b'\xff')])

    async def live(self):
        while True:
            self.bus.call('i')
            if not self.bus.pending:
                self.bus.drain()
                self.bus.check()
            self.sensor.step()
            await asyncio.sleep(0.001 if self.bus.pending else 0)


def compiler(*arguments, folder):
    subprocess.run(['gcc', '-w', '-I' + C, '-include', 'i2c.h', *arguments], cwd=folder, check=True)


def draw(seed):
    """The program of a seed, and what the C compiler says about each byte of it."""
    folder = os.path.join(BUILD, str(seed))
    shutil.rmtree(folder, ignore_errors=True)
    name, true = lines.draw(folder, seed)
    level = lines.LEVELS[seed % 4]
    compiler(level, *KEEP, '-g', lines.LINES, '-I' + os.path.join(folder, 'host'), 'app.c', 'parts.c', os.path.join(C, 'linux.c'),
             '-o', 'program', folder=folder)
    return folder, name, level, true


async def one(wire, folder, true, number):
    """Stop at byte `number` of the program, and ask for the line."""
    entry = true[number]
    before = sum(e['address'] == entry['address'] for e in true[:number])
    wire.erase()
    wire.sensor.registers.__init__()
    place = '*(unsigned char *) 0x%x' % entry['address']
    outside = gdb(wire.port, ['awatch ' + place, 'ignore 1 %d' % before, 'continue', 'monitor here', 'monitor who', 'python __import__("time").sleep(60)'])
    said, loop = [], asyncio.get_running_loop()
    program, started = None, len(wire.bus.history.events)
    try:
        async def read():
            while line := await loop.run_in_executor(None, outside.stdout.readline):
                said.append(line)
        reader = asyncio.create_task(read())
        await until(lambda: wire.bus.watches and wire.bus.stub.running)
        program = subprocess.Popen([os.path.join(folder, 'program')], cwd=folder)
        await until(lambda: re.search(r'process (\d+) \((.*)\)|no process', ''.join(said)) or program.poll() is not None)
        text = ''.join(said)
        kind, address, value = re.search(r'(read|write) 0x(\w+), (\d+)', text).groups()
        pid, name = re.search(r'process (\d+) \((.*)\)', text).groups()
        with open(os.path.join(folder, 'stack.gdb'), 'w') as f:
            f.write(STACK)
        inside = await loop.run_in_executor(None, lambda: subprocess.run(
            ['gdb-multiarch', '-nx', '-q', '-batch', '-p', pid, '-x', 'stack.gdb'], cwd=folder, capture_output=True, text=True, timeout=30))
        found = json.loads(re.search(r'@@(\{.*\})', inside.stdout)[1])
        mine = dict(kind=kind[0], address=int(address, 16), value=int(value), **found)
        return dict(byte=number + 1, pid=int(pid) == program.pid, line=int(pid) == program.pid and lines.same(mine, entry, stack=False),
                    stack=int(pid) == program.pid and lines.same(mine, entry), said=mine, true=entry)
    except Exception as e:
        return dict(byte=number + 1, pid=False, line=False, stack=False, true=entry,
                    error='%s: %s' % (type(e).__name__, e), said=''.join(said)[-300:],
                    program=program and program.poll(), expected=before,
                    passed=[str(e) for e in list(wire.bus.history.events)[started:]] if DEBUG else None)
    finally:
        outside.kill()
        outside.wait()
        await until(lambda: not wire.bus.stub.writer)
        if program:
            try:
                await loop.run_in_executor(None, lambda: program.wait(10))
            except subprocess.TimeoutExpired:
                program.kill()


async def random_programs(seeds):
    count, rows = int(os.environ.get('HOW', 5)), []
    began = time.time()
    with concurrent.futures.ProcessPoolExecutor(4) as pool:
        drawn = dict(zip(set(seeds), pool.map(draw, set(seeds))))
    print('%d programs made in %.0f s' % (len(seeds), time.time() - began), flush=True)
    async with Wire() as wire:
        for seed in seeds:
            began = time.time()
            folder, name, level, true = drawn[seed]
            pick = random.Random('byte %d' % seed)
            # The other programs read register 0 of the thermometer too
            mine = [n for n, e in enumerate(true) if e['address'] >> 8 != 0x4800]
            tried = [await one(wire, folder, true, n) for n in sorted(pick.sample(mine, min(count, len(mine))))]
            row = dict(seed=seed, program=name, level=level, bytes=len(tried), seconds=round(time.time() - began, 1),
                       **{k: sum(t[k] for t in tried) for k in ('pid', 'line', 'stack')},
                       wrong=[t for t in tried if not t['stack']])
            rows.append(row)
            print(json.dumps(row), flush=True)
    return rows


async def thermostat():
    """demos/wire-to-code/zephyr/thermostat.c, as it is. The limit it keeps in the EEPROM is 80, and
    then it is 21. Which process wrote the 21, and on which line?"""
    folder, source = os.path.join(BUILD, 'thermostat'), 'demos/wire-to-code/zephyr/thermostat.c'
    for stub in 'zephyr/kernel.h', 'zephyr/drivers/i2c.h':
        os.makedirs(os.path.dirname(os.path.join(folder, 'host', stub)), exist_ok=True)
        open(os.path.join(folder, 'host', stub), 'w').close()
    shutil.copy(os.path.join(ROOT, source), folder)
    compiler('-Os', '-g', lines.LINES, '-Ihost', '-Dk_msleep(ms)=usleep((ms) * 1000)', '-include', 'unistd.h', 'thermostat.c',
             os.path.join(C, 'linux.c'), '-o', 'thermostat', folder=folder)
    loop = asyncio.get_running_loop()
    async with Wire() as wire:
        limit = '*(unsigned char *) 0x500018'
        outside = gdb(wire.port, ['awatch %s if %s == 21' % (limit, limit), 'continue', 'monitor here', 'monitor who',
                                  'python __import__("time").sleep(60)'])
        said = []

        async def read():
            while line := await loop.run_in_executor(None, outside.stdout.readline):
                said.append(line)
        asyncio.create_task(read())
        await until(lambda: wire.bus.watches and wire.bus.stub.running)
        program = subprocess.Popen([os.path.join(folder, 'thermostat')], cwd=folder)
        try:
            await until(lambda: 'The byte goes on' in ''.join(said), 20)
            pid = re.search(r'process (\d+) \((.*)\)', ''.join(said))[1]
            commands = 'set pagination off', 'backtrace', 'frame function save_reading', 'info locals', 'detach'
            inside = await loop.run_in_executor(None, lambda: subprocess.run(
                ['gdb-multiarch', '-nx', '-q', '-batch', '-p', pid] + [w for c in commands for w in ('-ex', 'echo (gdb) %s\\n' % c, '-ex', c)],
                cwd=folder, capture_output=True, text=True, timeout=30))
        finally:
            program.kill()
            outside.kill()
            await until(lambda: not wire.bus.stub.writer)
            program.wait()
        print('--- GDB on the bus\n%s\n--- GDB on process %s\n%s' % (''.join(said), pid, inside.stdout))
        frame = re.search(r'save_reading \(.*?\) at thermostat\.c:(\d+)', inside.stdout)
        line = open(os.path.join(folder, 'thermostat.c')).read().splitlines()[int(frame[1]) - 1].strip() if frame else None
        good = int(pid) == program.pid and line == 'i2c_burst_write(bus, EEPROM, READING, reading, sizeof(reading));'
        print(json.dumps(dict(test='gdb-process', driver='i2c-gpio', process='thermostat', line='thermostat.c:%s' % (frame and frame[1]),
                              source=line, result='pass' if good else 'FAIL')), flush=True)


def main(names):
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))       # so that __aexit__ runs
    os.makedirs(BUILD, exist_ok=True)
    compiler('-O1', 'thermometer.c', 'linux.c', '-o', os.path.join(BUILD, 'thermometer'), folder=C)
    if names == ['thermostat']:
        return asyncio.run(thermostat())
    rows = asyncio.run(random_programs([int(n) for n in names]))
    print('%d of %d bytes traced to the right line, %d with the whole call stack, %d to the right process, in %d programs' % (
        sum(r['line'] for r in rows), sum(r['bytes'] for r in rows), sum(r['stack'] for r in rows),
        sum(r['pid'] for r in rows), len(rows)))


if __name__ == '__main__':
    assert MHZ == 60
    main(sys.argv[1:])
    ACORN.clear()
    ACORN.close()
