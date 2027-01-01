"""The steps that need the chip: which wire is which, how fast a wire rises, how long the controller waits,
and the exam. Importing this file opens the JTAG pins of the card, so run.py does it late.

The exam is ../pi/who.py. It was written for the bus that Linux makes itself, `i2c-gpio` on GPIO 3 and 4.
`prepare` changes what is different here, and nothing else: the wires, the name of the bus, the error
for "nobody answers", and how to see which process is inside the transfer."""

import asyncio
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import time

import pi

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pi'))
import drivers      # noqa: E402
import who          # noqa: E402
from acorn import uio, uo       # noqa: E402
from chameleon import asm       # noqa: E402
from debug import ACORN, until  # noqa: E402

BUS = None                                      # the number of the bus
SLOW = float(os.environ.get('SLOW', 1))         # the simulation needs more seconds for the same work
KEYS = 'pid', 'line', 'stack'


class There:
    """In place of the overlay that who.py loads. Here it is loaded once, for all steps. At the end of each
    of them nobody may be inside a transfer, because the next one loads the chip again."""
    def __init__(self, *_): pass
    def __enter__(self): pass
    def __exit__(self, *_): nobody()


def nobody():
    pi.wait_for(lambda: not pi.holders('/dev/i2c-%d' % BUS), (PATIENCE + 2) * SLOW)


def wires(board):
    drivers.filters(board, (0, 1))
    board.wires(**{'gpio%d' % pi.SCL: drivers.SCL, 'gpio%d' % pi.SDA: drivers.SDA})


def prepare(number):
    global BUS
    BUS = number
    who.DEVICE, who.BUILD, who.C = pi.TREE + '/dev/i2c-%d' % number, pi.BUILD, os.path.join(pi.BUILD, 'c')
    who.owner = lambda: pi.owner('/dev/i2c-%d' % number)
    who.until = lambda done, seconds=40: until(done, seconds * SLOW)
    drivers.bus_wires, drivers.Overlay = wires, There
    if 'PORT' in os.environ:                    # the test in simulation may use a few ports only
        usual = asyncio.start_server
        who.asyncio.start_server = lambda serve, address, _: usual(serve, address, int(os.environ['PORT']))
    os.makedirs(who.C, exist_ok=True)
    for name in 'i2c.h', 'thermometer.c', 'linux.c':
        with open(os.path.join(HERE, '..', 'pi', 'lines', name)) as f:
            text = f.read()
        if name == 'linux.c':       # i2c-gpio says ENXIO if nobody answers, i2c-designware EREMOTEIO
            for old, new in (('/dev/i2c-22', '/dev/i2c-%d' % number), ('errno != ENXIO', 'errno != EREMOTEIO')):
                assert old in text, old
                text = text.replace(old, new)
        with open(os.path.join(who.C, name), 'w') as f:
            f.write(text)
    who.compiler('-O1', 'thermometer.c', 'linux.c', '-o', os.path.join(pi.BUILD, 'thermometer'), folder=who.C)


def release():
    """Let go of all wires and stop the chip. First of all, whatever happened: a transfer of Linux that
    waits for the clock line cannot be stopped."""
    for line in 'ctrl 1', 'map fffff', 'tie 0':
        ACORN.ask(line)


# The wires -------------------------------------------------------------------------------------------
def which():
    """The chip pulls one wire low after the other, and the Pi says which pin is low."""
    ACORN.clear()
    ACORN.pins()                                # also gives the simulated wire time to rise
    free, seen = pi.pins(), {}
    assert [free[g][1] for g in (pi.SDA, pi.SCL)] == ['hi', 'hi'], 'a free wire is low: %s' % free
    for gpio in pi.SDA, pi.SCL:
        ACORN.wires(**{'gpio%d' % gpio: uo(0)})         # an output of the chip that nobody uses is low
        ACORN.pins()
        seen[gpio] = [g for g, (_, level, _) in pi.pins().items() if level == 'lo']
    ACORN.clear()
    if any(seen[g] != [g] for g in seen):
        raise pi.Stop('the wires are not where they should be. Pulled low, and seen low by the Pi: %s' % seen)
    return dict(sda='GPIO %d, w0, ball J2' % pi.SDA, scl='GPIO %d, w1, ball K2' % pi.SCL)


def rise():
    """From the release to a high level at the chip, in ns, for SDA and SCL. Both pull-ups are on, that of
    the RP1 and that of the FPGA. This is the time to the threshold of the input, not from 30 to 70 %."""
    def clocks(pin, **map_):
        ACORN.clear()
        ACORN.ask('level ff80')
        ACORN.wires(**map_)
        ACORN.load(3, os.path.join(HERE, 'rise.cham'), 1, outs=(pin,), ins=(pin,), open_drain=(pin,))
        ACORN.start(3)
        words = ACORN.get(3, 64, timeout=10 * SLOW)
        return [b - a & 0xFFFFFFFF for a, b in zip(words[::2], words[1::2])]
    zero = sorted(clocks(uio(2)))[16]           # a pin without a wire is high at once
    found = {}
    for name, gpio in ('sda', pi.SDA), ('scl', pi.SCL):
        times = sorted(round((c - zero) * 1000 / 60) for c in clocks(uio(0), **{'gpio%d' % gpio: uio(0)}))
        found[name] = dict(least=times[0], middle=times[16], most=times[-1])
    ACORN.clear()
    return dict(ns=found, step_ns=67)


# How long does the controller wait? ------------------------------------------------------------------
class Hold:
    """Stands where GDB's server is. It lets the byte go after some seconds."""
    at, writer = None, None

    def __init__(self, bus, address, read, seconds):
        self.bus, self.watch, self.seconds, self.began, self.timer = bus, (address, read), seconds, None, None
        bus.stub = self
        bus.set_watches([self.watch])

    def frozen(self):
        p = self.bus.pending
        if self.began or not p.matches(self.watch[0], [self.watch[1]]):
            return self.bus.release()
        self.levels = ACORN.pins() & 3          # GPIO 14 and 15, as the chip sees them
        self.began = time.monotonic()
        self.timer = asyncio.get_running_loop().call_later(self.seconds, self.go)

    def go(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
            self.held = time.monotonic() - self.began
            self.bus.release()

    def end(self):
        self.go()
        self.bus.set_watches([])


async def linux(*words):
    """One transfer, in a process of its own."""
    p = await asyncio.create_subprocess_exec(sys.executable, os.path.join(HERE, 'i2c.py'), '/dev/i2c-%d' % BUS, *words,
                                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate(), 60 * SLOW)
    except asyncio.TimeoutError:
        raise pi.Stop('a transfer did not come back from the kernel in %d s' % (60 * SLOW))
    if p.returncode:
        raise pi.Stop('i2c.py %s: %s' % (' '.join(words), err.decode()[-300:]))
    return json.loads(out)


async def quiet(wire):
    """Nobody else on the bus."""
    for p in wire.others:
        p.kill()
        await asyncio.get_running_loop().run_in_executor(None, p.wait)
    wire.others = []
    await asyncio.get_running_loop().run_in_executor(None, nobody)


async def direct():
    """The EEPROM of the chip alone on the wires, without the debugger. It never holds the clock. So if this
    works and the same transfer through the debugger does not, the controller does not wait for the clock."""
    ACORN.clear()
    both = drivers.SCL, drivers.SDA
    ACORN.load(1, 'eeprom24xx/eeprom24xx.cham', 1, outs=both, ins=both, open_drain=both, room=256,
               out_right=False, in_right=False, out_base=1, in_base=1)
    wires(ACORN)
    ACORN.start(1)

    async def look():                           # only the simulation needs this: its time stands still otherwise
        while True:
            ACORN.pins()
            await asyncio.sleep(0)
    clock = asyncio.create_task(look())
    wrong = await plain(0xA5)
    clock.cancel()
    return wrong or 'right'


async def plain(value):
    """Write a byte and read it back, without a stop. Returns what went wrong, or None."""
    for _ in range(3):                          # an EEPROM may still be busy with the byte before
        wrote = await linux('write', '50', '30', '%x' % value)
        if wrote['error'] != 'EREMOTEIO':
            break
    await asyncio.sleep(0.02)
    got = await linux('read', '50', '30', '1')
    if wrote['error'] or got['error']:
        return 'the driver says %s' % (wrote['error'] or got['error'])
    if got['got'] != '%02x' % value:
        return 'it wrote %02x and read %s' % (value, got['got'])


async def hold(wire, kind, seconds, value):
    """The chip holds the clock at one byte. What does Linux do?"""
    wire.erase(bytes(0x18) + bytes([value ^ 0xFF, value]))
    h = Hold(wire.bus, 0x500018 if kind == 'write' else 0x500019, kind == 'read', seconds)
    words = ('write', '50', '18', '%x' % value) if kind == 'write' else ('read', '50', '18', '2')
    began = time.monotonic()
    row = await linux(*words)
    ended = row.pop('ended')
    row = dict(kind=kind, hold=seconds, **row)
    if wire.pump.done():                        # the loop that serves the chip broke off
        wire.pump.result()
    if h.began is None:
        row['result'] = 'the chip saw no such byte'
    else:
        # From the stop to the end of the call. The host sees the stop a little late, a slow one after the end
        row['after_stop'] = max(0, round(ended - h.began, 3))
        row['levels'] = 'SCL %d, SDA %d' % (h.levels >> 1, h.levels & 1)
        over = h.timer is None
        h.go()
        right = row['got'] == '%02x%02x' % (value ^ 0xFF, value)
        if kind == 'write':
            await asyncio.sleep(0.05)
            right = ACORN.read(wire.memory.labels['mem'] + 0x18)[0] >> 24 == value
        if row['error']:
            row['result'] = 'gave up'
        elif not over:
            row['result'] = 'did not wait'
        else:
            row['result'] = 'waited' if right else 'waited, wrong byte'
    h.end()
    row['lasted'] = round(time.monotonic() - began, 3)
    return row


def numbers(name, default):
    return [float(w) for w in os.environ.get(name, default).split(',')]


PATIENCE = 10                   # seconds, by I2C_TIMEOUT. The same as in the exam on i2c-gpio
NEED = float(os.environ.get('NEED', 2))         # without this much patience there is no exam


async def measure(say):
    """Holds of growing length, with the timeout as the driver sets it, then with 0.1 s and with 10 s."""
    rows, value = [], 0x21
    say(dict(direct=await direct()))

    async def series(timeout, holds):
        nonlocal value
        if timeout:
            await linux('timeout', str(round(timeout * 100)))
        for kind in 'write', 'read':
            gone = 0
            for seconds in holds:
                if gone == 2:                   # two give-ups say enough
                    break
                async with who.Wire() as wire:
                    await quiet(wire)
                    if not rows:
                        wrong = await plain(0x5A)
                        say(dict(plain=wrong or 'right'))
                    value = value + 7 & 0xFF
                    row = dict(timeout=timeout or 'as the driver sets it', **await hold(wire, kind, seconds, value))
                # The chip was in the middle of a byte when Linux gave up, so it starts again
                if row['result'] != 'waited':
                    gone += 1
                    async with who.Wire() as wire:
                        await quiet(wire)
                        row['next'] = await plain(value) or 'right'
                rows.append(row)
                say(row)
    await series(None, numbers('HOLDS', '0.01,0.1,0.5,0.9,1.1,2,5'))
    await series(float(os.environ.get('SHORT', 0.1)), numbers('HOLDS_SHORT', '0.05,0.2'))
    await series(PATIENCE, numbers('HOLDS_LONG', '0.01,0.1,0.5,1,2,5,9,12'))
    return rows


def verdict(said_first, rows):
    """What the holds say, in words, and whether the exam can run."""
    said = {}
    for timeout in dict.fromkeys(r['timeout'] for r in rows):
        mine = [r for r in rows if r['timeout'] == timeout]
        waited = [min([max([r['hold'] for r in mine if r['kind'] == kind and r['result'] == 'waited'], default=0)]) for kind in ('write', 'read')]
        gave = [r['after_stop'] for r in mine if r['result'] == 'gave up']
        said[str(timeout)] = dict(waited=min(waited), gave_up_after=[min(gave), max(gave)] if gave else None)
    long = said[str(PATIENCE)]
    if long['waited'] >= NEED:
        return said, None
    if said_first['direct'] != 'right':
        return said, 'a plain transfer fails, also without the debugger and without a held clock: %s' % said_first['direct']
    if said_first['plain'] != 'right' or any(r['result'] in ('did not wait', 'waited, wrong byte') for r in rows):
        return said, 'the controller does not wait for a held clock. Without the debugger a transfer is right, through it: %s' % said_first['plain']
    if long['gave_up_after']:
        return said, 'the controller gives up after %s to %s s, also with I2C_TIMEOUT at %d s. GDB needs up to %g s to attach' % (
            *long['gave_up_after'], PATIENCE, NEED)
    return said, 'the holds did not work: %s' % rows[-1]['result']


# The exam ----------------------------------------------------------------------------------------------
class Free(who.Wire):
    """The control: the chip compares and reports as before, but it does not hold the wire. Then the
    program is somewhere else when the debugger comes, and the line has to be lost."""

    async def __aenter__(self):
        await super().__aenter__()
        bus, nop = self.bus, asm.assemble_one('.program free\n    nop\n    ret\n').words
        ACORN.write(bus.program.labels['hit'] + 1, nop[:1])         # was: wait for the host
        ACORN.write(bus.program.labels['tracepush'], nop[1:])       # the trace waits for the host too
        drain = bus.drain

        def forget():
            bus.changed = None
            drain()
        bus.drain = forget
        return self


def reason(miss):
    """Why a byte is a miss, in a few words."""
    if 'error' not in miss:
        return 'another process' if not miss['pid'] else 'another line' if not miss['line'] else 'a call is missing in the stack'
    code, said = miss.get('program'), miss.get('said', '')
    if code is not None and code < 0:
        return 'the program died (signal %d)' % -code
    if code == 3:
        return 'the driver gave the program an error'
    if 'no process is inside' in said:
        return 'GDB stopped, but no process was inside a transfer'
    if found := re.search(r'process \d+ \((.*)\)\.', said):
        return 'another process' if found[1] != 'program' else 'the program was gone when GDB came'
    return 'GDB did not stop'


def run(seeds, path, minutes, free=False, chunk=20):
    """who.py with these seeds. Each row goes to the file at once. A seed that has a row there does not run again."""
    def rows():
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [json.loads(line) for line in f if line.startswith('{')]
    end, usual = time.monotonic() + minutes * 60, who.Wire
    had = {r['seed'] for r in rows()}
    left = [s for s in seeds if s not in had]
    with open(path, 'a') as f:
        def tee(text, flush=True):
            print(text, flush=True)
            if text.startswith('{'):
                f.write(text + '\n')
                f.flush()
        who.print, who.Wire = tee, Free if free else usual
        try:
            while left and time.monotonic() < end:
                part, left = left[:chunk], left[chunk:]
                with contextlib.suppress(asyncio.TimeoutError):
                    asyncio.run(asyncio.wait_for(who.random_programs(part), end - time.monotonic()))
        finally:
            who.Wire = usual
            del who.print
    return [r for r in rows() if r['seed'] in seeds]


def count(rows, seeds, each):
    """The score. A byte that was not reached is a miss."""
    why = {}
    for miss in (m for r in rows for m in r['wrong']):
        why[reason(miss)] = why.get(reason(miss), 0) + 1
    done = sum(r['bytes'] for r in rows)
    missing = each * (len(seeds) - len(rows))
    if missing:
        why['not reached'] = missing
    return dict(programs=len(seeds), bytes=done + missing, **{k: sum(r[k] for r in rows) for k in KEYS}, misses=why)


def thermostat():
    """The story of who.py. Its last line is the result. It names the driver of the earlier run, so the
    name is put right here."""
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        asyncio.run(who.thermostat())
    text = said.getvalue()
    print(text, flush=True)
    return dict(json.loads(re.findall(r'^\{.*\}$', text, re.M)[-1]), driver=pi.DRIVER)
