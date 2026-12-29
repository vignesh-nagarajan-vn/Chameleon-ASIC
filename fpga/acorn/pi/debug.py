"""GDB on real wires: the demos H5 of demos/breakpoints and demos/serial-break, with Linux on
both sides of the chip. Runs on the Raspberry Pi of the card, as root. Needs gdb-multiarch.

    sudo python3 debug.py i2c       the kernel's at24 driver reads an EEPROM through the chip
    sudo python3 debug.py history   GDB finds the write that broke a byte, by going back
    sudo python3 debug.py serial    a shell gets a command that GDB changed on the wire
    sudo python3 debug.py through   256 random bytes through the chip, 16 times, without GDB

The stub, the history and the host side are the files of the demos. Only the class below is
new: it stands where the simulation was. The EEPROM is a second engine of the same chip. Its
bus is a wire inside the FPGA (`tie` in top.v)."""

import asyncio
import json
import os
import random
import subprocess
import sys
import time
import types

from acorn import MHZ, ROOT, Acorn, uio
import drivers

BREAKPOINTS, SERIAL = (os.path.join(ROOT, 'demos', d) for d in ('breakpoints', 'serial-break'))
sys.path.insert(0, BREAKPOINTS)
ACORN = Acorn()


def log(text):
    print('chip: ' + text, flush=True)


class Board:
    """demos/breakpoints/board.py, with the card for the simulation."""

    def __init__(self, *_):
        self.clock = self.irq = self.busy = 0
        self.last = int(ACORN.ask('ticks').split()[0])

    def call(self, command):
        if command[0] == 'i':
            now = int(ACORN.ask('ticks').split()[0])
            self.clock += now - self.last & 0xFFFFFFFF
            self.last = now
            self.irq = ACORN.pins() >> 8 + 6 & 1
        return ''

    def write(self, address, words):
        ACORN.write(address, words)

    def read(self, address, count=1):
        return ACORN.read(address, count)


sys.modules['board'] = types.SimpleNamespace(ROOT=ROOT, Board=Board, log=log)


def bench(folder, name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(folder, 'bench.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


OVERLAY = """/dts-v1/; /plugin/;
/ { compatible = "brcm,bcm2712";
  fragment@0 { target-path = "/"; __overlay__ {
    chameleon-i2c { compatible = "i2c-gpio"; #address-cells = <1>; #size-cells = <0>;
      scl-gpios = <&gpio 3 6>; sda-gpios = <&gpio 4 6>; i2c-gpio,delay-us = <5>; i2c-gpio,timeout-ms = <60000>;
      eeprom@50 { compatible = "atmel,24c02"; reg = <0x50>; };
    }; }; }; };
"""


class Eeprom:
    """The overlay above: a bus that waits up to a minute for SCL, and an EEPROM on it."""

    def __enter__(self):
        with open('/tmp/chameleon-i2c.dts', 'w') as f:
            f.write(OVERLAY)
        drivers.sh('dtc', '-q', '-@', '-I', 'dts', '-O', 'dtb', '-o', '/tmp/chameleon-i2c.dtbo', '/tmp/chameleon-i2c.dts')
        drivers.sh('modprobe', 'at24')
        self.overlay = drivers.Overlay('/tmp/chameleon-i2c.dtbo')
        self.overlay.__enter__()
        find = lambda: subprocess.getoutput('ls -d /sys/bus/i2c/devices/*-0050/eeprom 2>/dev/null').split()     # noqa: E731
        return drivers.wait_for(find)[0]

    def __exit__(self, *_):
        self.overlay.__exit__()


def gdb(port, script):
    commands = ['set pagination off', 'set confirm off', 'set architecture i386', 'target remote 127.0.0.1:%d' % port, *script]
    return subprocess.Popen(['gdb-multiarch', '-nx', '-q', '-batch'] + [w for c in commands for w in ('-ex', 'echo (gdb) ' + c.replace('\\', '\\\\') + '\\n', '-ex', c)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


async def follow(process):
    loop, lines = asyncio.get_running_loop(), []
    while line := await loop.run_in_executor(None, process.stdout.readline):
        lines.append(line.rstrip())
        print('  ' + line.rstrip(), flush=True)
    return lines


async def until(done, seconds=40):
    end = time.time() + seconds
    while not done():
        assert time.time() < end, 'nothing happened'
        await asyncio.sleep(0.01)


async def i2c(r, mode):
    module = bench(BREAKPOINTS, 'i2c_bench')
    ACORN.clear()
    ACORN.ask('level ff80')                         # the pull-ups of the bus inside
    ACORN.ask('tie 1')
    bus = module.Bus(None, None)
    ACORN.next = 256
    memory = ACORN.load(1, 'eeprom24xx/eeprom24xx.cham', 1, outs=(uio(6), uio(7)), ins=(uio(6), uio(7)),
                        open_drain=(uio(6), uio(7)), room=256, out_right=False, in_right=False, out_base=1, in_base=1)
    text = ('serial number %06d' % r.randrange(1000000)).encode()
    if mode == 'through':
        text = bytes(r.randrange(256) for _ in range(256))
    ACORN.write(memory.labels['mem'], [v << 24 for v in text])
    ACORN.start(1)
    drivers.bus_wires(ACORN)
    inside = lambda: bytes(w >> 24 for w in ACORN.read(memory.labels['mem'], 64))      # noqa: E731

    async def live():
        while True:
            bus.call('i')
            if not bus.pending:
                bus.drain()
                bus.check()
            await asyncio.sleep(0.001 if bus.pending else 0)
    server = await asyncio.start_server(bus.stub.serve, '127.0.0.1', 0)
    port = server.sockets[0].getsockname()[1]
    pump = asyncio.create_task(live())
    loop = asyncio.get_running_loop()

    def linux(path, at, data=None):
        fd = os.open(path, os.O_RDWR)
        try:
            os.lseek(fd, at, 0)
            return os.read(fd, 20) if data is None else os.write(fd, data)
        finally:
            os.close(fd)
    try:
        # The driver reads one byte when it starts
        entry = Eeprom()
        path = await loop.run_in_executor(None, entry.__enter__)
        try:
            read = lambda: loop.run_in_executor(None, linux, path, 0)      # noqa: E731
            assert await read() == text[:20], 'through the chip, without a breakpoint'
            if mode == 'through':
                whole = lambda: open(path, 'rb', buffering=0).read(256)      # noqa: E731
                good = sum([await loop.run_in_executor(None, whole) == text for _ in range(16)])
                assert good == 16, '%d of 16 reads are right' % good
                return dict(driver='at24', bytes_read=16 * 256)
            if mode == 'i2c':
                at = 14 + r.randrange(5)
                new = ord('0') + (text[at] - ord('0') + 1 + r.randrange(9)) % 10
                debugger = gdb(port, ['rwatch *(unsigned char *) 0x5000%02x' % at, 'continue', 'print *(char *) 0x5000%02x' % at,
                                      "set var *(char *) 0x5000%02x = '%c'" % (at, new), 'delete', 'detach'])
                lines = asyncio.create_task(follow(debugger))
                await until(lambda: bus.watches and bus.stub.running)
                got = await read()
                await lines
                want = bytearray(text[:20])
                want[at] = new
                print('the memory holds  ', inside()[:20].decode())
                print('Linux read        ', got.decode(), flush=True)
                assert got == want and inside()[:20] == text[:20]
                assert (await read()) == text[:20], 'the next read, without GDB'
                return dict(driver='at24', memory=text[:20].decode(), linux_read=got.decode())
            # Three programs of Linux share the memory. The second writes one entry too many
            limit, log_at = 0x30, 0x2C
            write = lambda a, d: loop.run_in_executor(None, linux, path, a, d)      # noqa: E731
            await write(limit, b'P')
            bad = r.randrange(0x20, 0x4F)
            values = [r.randrange(0x20, 0x4F) for _ in range(4)] + [bad]
            for k, v in enumerate(values):                  # the bug: five entries, there is room for four
                await write(log_at + k, bytes([v]))
            await write(0x31, b'x')
            place = '*(char *) 0x5000%02x' % limit
            debugger = gdb(port, ["rwatch %s if %s != 'P'" % (place, place), 'continue', 'delete', 'watch ' + place, 'reverse-continue',
                                  'monitor trace', 'delete', 'continue', "set var %s = 'P'" % place, 'detach'])
            lines = asyncio.create_task(follow(debugger))
            await until(lambda: bus.watches and bus.stub.running)
            got = await loop.run_in_executor(None, linux, path, limit)
            lines = await lines
            assert got[0] == ord('P') and inside()[limit] == bad
            shown = '\n'.join(lines)
            assert "Old value = %d" % bad in shown and "New value = 80 'P'" in shown, 'GDB did not show the write'
            return dict(driver='at24', found='the write of %d at 0x%x, the fifth entry of a list for four' % (bad, limit))
        finally:
            await loop.run_in_executor(None, entry.__exit__)
    finally:
        pump.cancel()
        server.close()


async def serial(r):
    module = bench(SERIAL, 'serial_bench')
    ACORN.clear()

    class Line(module.Line):
        def poll(self):
            """What the simulation did for the two guests is Linux's own port here."""
            head, self.tail = self.read(self.program.labels['head'], 2)
            moved = head != self.head
            while self.head != head:
                n = (head if head > self.head else module.serialbreak.RING) - self.head
                self.stream += bytes(self.read(self.program.labels['ring'] + self.head, n))
                self.head = (self.head + n) % module.serialbreak.RING
            return moved, (self.head - self.tail) % module.serialbreak.RING, moved

    line = Line(None, None)
    ACORN.wires(gpio14=16, gpio15=0)

    async def live():
        while True:
            line.call('i')
            if not line.pending:
                line.poll()
                if line.irq:
                    await line.stopped()
            await asyncio.sleep(0.001)
    server = await asyncio.start_server(line.stub.serve, '127.0.0.1', 0)
    port = server.sockets[0].getsockname()[1]
    pump = asyncio.create_task(live())
    folder = '/tmp/chameleon-serial'
    os.makedirs(folder, exist_ok=True)
    name = 'thesis-%04d.txt' % r.randrange(10000)
    with open(os.path.join(folder, name), 'w') as f:
        f.write('three years of work\n')
    fd = drivers.open_port(module.BAUD)
    os.set_blocking(fd, True)
    stop = r"rwatch *(char *) 0x0a72 if ((char *) $pc)[1] == 'm'"
    debugger = gdb(port, [stop, 'continue', 'x/s $pc', "set var ((char *) $pc)[0] = 'l'", "set var ((char *) $pc)[1] = 's'",
                          "set var ((char *) $pc)[5] = 'l'", 'stepi 2', 'x/s $pc - 2', 'detach'])
    try:
        lines = asyncio.create_task(follow(debugger))
        await until(lambda: line.watches and line.stub.running)
        # Linux types on one wire. The shell gets what comes back on the other
        typed = 'cd %s\nrm -rf %s\nexit\n' % (folder, name)
        shell = subprocess.Popen(['sh', '-v'], stdin=fd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        os.write(fd, typed.encode())
        loop = asyncio.get_running_loop()
        said, _ = await asyncio.wait_for(loop.run_in_executor(None, shell.communicate), 60)
        await lines
        print('typed: ' + typed.replace('\n', ' | '))
        print('the shell saw and answered:\n' + said, flush=True)
        assert os.path.exists(os.path.join(folder, name)), 'the file is gone'
        assert 'ls -rl ' + name in said and 'rm' not in said
        return dict(driver='pl011', typed='rm -rf ' + name, shell_ran='ls -rl ' + name)
    finally:
        if debugger.poll() is None:
            debugger.kill()
        os.close(fd)
        pump.cancel()
        server.close()


def main(names):
    failed = 0
    seed = os.environ.get('SEED', '20270118')
    for name in names or ('i2c', 'history', 'serial'):
        r, row, began = random.Random(seed + 'gdb' + name), dict(test='gdb-' + name), time.time()
        try:
            row.update(asyncio.run(serial(r) if name == 'serial' else i2c(r, name)))
            row['result'] = 'pass'
        except Exception as e:
            row.update(result='FAIL', error='%s: %s' % (type(e).__name__, e))
            failed += 1
        row['seconds'] = round(time.time() - began, 1)
        print(json.dumps(row), flush=True)
    ACORN.clear()
    ACORN.close()
    return failed


if __name__ == '__main__':
    assert MHZ == 60
    sys.exit(main(sys.argv[1:]))
