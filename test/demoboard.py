"""The Tiny Tapeout demo board around the simulated chip.

The files the board runs (tools/chameleon/host.py and everything under
bringup/) import MicroPython's `time` and use the `tt` object of the Tiny
Tapeout SDK. This module stands in for the board below them, so the same
source runs unchanged against the RTL:

- `Board` is the wiring: the RP2350's GPIO registers, the pads they share with
  the chip, the project multiplexer that selects a design, the board pull-ups
  and the project clock. It offers `machine.Pin`, `machine.PWM` and
  `machine.mem32`, enough for the SDK's own source to run on it as well.
- `Tt` is a small `tt` with only the calls bringup/README.md uses.
- `board_files` builds the board's file system from the `mpremote fs cp`
  commands in the README and makes it importable for a while.

GPIO numbers and the behavior of each SDK call were read from
tt-micropython-firmware v3.1.3 (commit f2e54eb). No SDK code is copied here.

Board code blocks, so it runs in a thread (cocotb.task.bridge). Simulated time
moves only when it touches a pin (ACCESS_NS) or sleeps. MicroPython needs
longer than ACCESS_NS for a pin access, which only stretches the waveforms.
"""

import contextlib
import os
import re
import shutil
import sys
import tempfile
import time
import types
from unittest import mock

import cocotb
from cocotb.clock import Clock
from cocotb.simtime import get_sim_time
from cocotb.task import bridge, resume
from cocotb.triggers import First, Timer, ValueChange

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
README = os.path.join(ROOT, 'bringup', 'README.md')
PROJECT = 'tt_um_vignesh_nagarajan_vn_chameleon'

ACCESS_NS = 100

# RP2350 GPIO numbers on demo board v3 (SDK: ttboard/pins/gpio_map_dbv3.py).
CENA, NCRST, CINC = 0, 1, 2      # project multiplexer
NPROJECTRST, PROJCLK = 14, 16
UI, UIO, UO = 17, 25, 33         # first GPIO of each byte
PULLED_UP = 1 << NPROJECTRST     # the board's reset button circuit
SELECT = 5                       # this design's position on the multiplexer

SIO = 0xD000_0000                # single-cycle IO block, RP2350 datasheet 3.1.11


def field(word, first, width=8):
    return word >> first & (1 << width) - 1


class Board:
    """`stuck` maps a chip pin such as 'uio3' or 'uo7' to a level, a fault at
    the pad: neither the RP2350 nor the chip can move it."""

    def __init__(self, dut, stuck=None):
        self.dut = dut
        self.out = self.oe = 0         # RP2350 GPIO output and enable, 48 bits
        self.clock = self.pwm_hz = None
        self.selected = False
        self.count = 0                 # multiplexer position
        self.contention = []           # pads driven both ways at once
        self.trace = []                # (time in ns, ui, uo, uio) at each change
        self.stuck = {}
        for name, level in (stuck or {}).items():
            base = {'ui': UI, 'uio': UIO, 'uo': UO}[name.rstrip('01234567')]
            self.stuck[base + int(name[-1])] = level
        self.pads = 0
        self.unknown = 0               # pads the chip drives with X
        self._settle()
        self._watch = cocotb.start_soon(self._follow_chip())

    # The pads.

    async def _follow_chip(self):
        dut = self.dut
        while True:
            await First(ValueChange(dut.uo_out), ValueChange(dut.uio_out),
                        ValueChange(dut.uio_oe))
            self._settle()

    @staticmethod
    def _chip(handle):
        """(level, unknown) bits of a chip output byte."""
        value = handle.value
        if value.is_resolvable:
            return int(value), 0
        bits = str(value)
        return (int(''.join(str(int(b == '1')) for b in bits), 2),
                int(''.join(str(int(b not in '01')) for b in bits), 2))

    def _settle(self):
        """Resolve every pad from its drivers and give the chip its inputs."""
        dut = self.dut
        pads = self.out & self.oe | PULLED_UP & ~self.oe
        unknown = 0
        if self.selected:
            uo, uo_x = self._chip(dut.uo_out)
            uio, uio_x = self._chip(dut.uio_out)
            oe, oe_x = self._chip(dut.uio_oe)
            pads |= uo << UO | (uio & oe) << UIO & ~self.oe
            unknown = uo_x << UO | (uio_x & oe | oe_x) << UIO & ~self.oe
            both = field(self.oe, UIO) & oe
            if both & (uio ^ field(self.out, UIO)):
                self.contention.append((get_sim_time('ns'), both))
        for gpio, level in self.stuck.items():
            pads = pads & ~(1 << gpio) | level << gpio
        self.pads, self.unknown = pads, unknown
        # An unselected design gets no clock, no inputs and stays in reset.
        on = self.selected
        dut.ena.value = int(on)
        dut.rst_n.value = field(pads, NPROJECTRST, 1) if on else 0
        dut.ui_in.value = field(pads, UI) if on else 0
        dut.uio_in.value = field(pads, UIO) if on else 0
        if self.clock is None:
            dut.clk.value = field(pads, PROJCLK, 1) if on else 0
        point = (field(pads, UI), field(pads, UO), field(pads, UIO))
        if not self.trace or self.trace[-1][1:] != point:
            self.trace.append((get_sim_time('ns'),) + point)

    def _drive(self, out, oe):
        was = self.pads
        self.out, self.oe = out, oe
        now = out & oe
        if not now >> NCRST & 1:
            self.count = 0
        elif now >> CINC & 1 and not was >> CINC & 1:
            self.count += 1
        self.selected = bool(now >> CENA & 1) and self.count == SELECT
        self._run_clock()
        self._settle()

    def _run_clock(self):
        want = self.pwm_hz if self.selected else None
        if (self.clock and self.clock[0]) == want:
            return
        if self.clock:
            self.clock[1].cancel()
            self.clock = None
        if want:
            period = 2 * round(5e11 / want)
            self.clock = want, cocotb.start_soon(
                Clock(self.dut.clk, period, unit='ps').start())

    # What board code calls. These run in the board's thread.

    def drive(self, out, oe):
        @resume
        async def go():
            await Timer(ACCESS_NS, 'ns')
            self._drive(out, oe)
        go()

    def write(self, first, width, value, enable=False):
        """Write a field of the output (or output enable) register."""
        mask = (1 << width) - 1 << first
        value = value << first & mask
        if enable:
            self.drive(self.out, self.oe & ~mask | value)
        else:
            self.drive(self.out & ~mask | value, self.oe)

    def read(self, first=0, width=48):
        @resume
        async def go():
            await Timer(ACCESS_NS, 'ns')
            assert not field(self.unknown, first, width), 'the board read an X'
            return field(self.pads, first, width)
        return go()

    def pwm(self, hz):
        @resume
        async def go():
            await Timer(ACCESS_NS, 'ns')
            self.pwm_hz = hz
            self._run_clock()
            self._settle()
        go()

    def sleep(self, seconds):
        @resume
        async def go():
            await Timer(max(1, round(seconds * 1e9)), 'ns')
        go()

    def ticks_ms(self):
        return int(get_sim_time('ms'))

    # MicroPython modules.

    def modules(self):
        """Stand-ins for `machine`, `rp2` and `micropython`."""
        board = self

        class Pin:
            IN, OUT, OPEN_DRAIN = 0, 1, 2
            PULL_UP, PULL_DOWN = 1, 2
            IRQ_FALLING, IRQ_RISING = 4, 8

            def __init__(self, gpio, mode=None, pull=None):
                self.gpio = gpio
                self.init(mode, pull)

            def init(self, mode=None, pull=None, value=None, drive=None):
                if value is not None:
                    self.value(value)
                if mode is not None:
                    if self.gpio == PROJCLK and board.pwm_hz:
                        board.pwm(None)     # back from the PWM to plain IO
                    board.write(self.gpio, 1, int(mode == self.OUT), enable=True)

            def value(self, level=None):
                if level is None:
                    return board.read(self.gpio, 1)
                board.write(self.gpio, 1, int(bool(level)))

            __call__ = value

            def toggle(self):
                board.write(self.gpio, 1, ~board.out >> self.gpio & 1)

            def irq(self, handler=None, trigger=None):
                pass                        # nobody presses the clock button

        class PWM:
            def __init__(self, pin):
                assert pin.gpio == PROJCLK, 'only the project clock has a PWM model'
                self.hz = 0

            def freq(self, hz=None):
                if hz is None:
                    return self.hz
                self.hz = hz
                board.pwm(hz)

            def duty_u16(self, duty):
                pass

            def deinit(self):
                board.pwm(None)

        class Mem32:
            """The SIO GPIO registers, low word and high word of each."""
            def __getitem__(self, addr):
                if addr in (SIO + 4, SIO + 8):          # GPIO_IN, GPIO_HI_IN
                    return board.read(32 * (addr == SIO + 8), 32)
                word = {0x10: board.out, 0x30: board.oe}[addr - SIO & ~4]
                return word >> 32 * (addr >> 2 & 1) & 0xFFFF_FFFF

            def __setitem__(self, addr, word):
                reg, shift = addr - SIO & ~4, 32 * (addr >> 2 & 1)
                word, keep = word << shift, ~(0xFFFF_FFFF << shift)
                out, oe = board.out, board.oe
                out, oe = {0x10: lambda: (out & keep | word, oe),
                           0x18: lambda: (out | word, oe),
                           0x20: lambda: (out & ~word, oe),
                           0x28: lambda: (out ^ word, oe),
                           0x30: lambda: (out, oe & keep | word),
                           0x38: lambda: (out, oe | word),
                           0x40: lambda: (out, oe & ~word)}[reg]()
                board.drive(out, oe)

        class Timer_:
            PERIODIC = 1

            def init(self, **_):
                pass

            deinit = init

        class ADC:
            CORE_TEMP = 4

            def __init__(self, pin):
                pass

        def asm_pio(**_):
            return lambda f: f

        hz = [125_000_000]

        def freq(value=None):
            if value is None:
                return hz[0]
            hz[0] = value

        return {
            'machine': types.SimpleNamespace(Pin=Pin, PWM=PWM, mem32=Mem32(), Timer=Timer_,
                                             ADC=ADC, freq=freq),
            'rp2': types.SimpleNamespace(asm_pio=asm_pio,
                                         PIO=types.SimpleNamespace(OUT_HIGH=3)),
            'micropython': types.SimpleNamespace(native=lambda f: f, const=lambda v: v),
        }

    def clock_patches(self):
        """MicroPython's additions to `time`, on simulated time."""
        return [mock.patch.object(time, name, f, create=True) for name, f in (
            ('sleep', self.sleep),
            ('sleep_ms', lambda n: self.sleep(n * 1e-3)),
            ('sleep_us', lambda n: self.sleep(n * 1e-6)),
            ('ticks_ms', self.ticks_ms),
            ('ticks_diff', lambda a, b: a - b))]


class Value:
    """What reading an SDK port gives: not an int, but int() accepts it."""
    def __init__(self, value):
        self._value = value

    def __int__(self):
        return self._value


class Port:
    def __init__(self, board, first, write=None):
        self.board, self.first, self.enable = board, first, write == 'oe'
        self.writable = write is not None

    @property
    def value(self):
        if self.enable:
            return Value(field(self.board.oe, self.first))
        return Value(self.board.read(self.first, 8))

    @value.setter
    def value(self, value):
        # The SDK logs an error and drops the write. Here it is a test failure.
        assert self.writable, 'write to an SDK port that is read-only'
        assert isinstance(value, int) and 0 <= value <= 255, value
        self.board.write(self.first, 8, value, enable=self.enable)


class RPMode:
    SAFE, ASIC_RP_CONTROL, ASIC_MANUAL_INPUTS = 0, 1, 2


class Tt:
    """The part of the SDK's DemoBoard that bringup/README.md uses."""

    def __init__(self, board):
        self._board = board
        self._pins = board.modules()['machine']
        self.ui_in = Port(board, UI, 'out')
        self.uio_in = Port(board, UIO, 'out')
        self.uio_oe_pico = Port(board, UIO, 'oe')
        self.uio_out = Port(board, UIO)
        self.uo_out = Port(board, UO)
        self.shuttle = types.SimpleNamespace(
            **{PROJECT: types.SimpleNamespace(enable=self._enable)})
        self._mode = None
        self.mode = RPMode.ASIC_RP_CONTROL    # the default in the SDK's config.ini

    def _enable(self):
        """Reset the multiplexer, then step it to the design."""
        pin, out = self._pins.Pin, self._pins.Pin.OUT
        self.uio_oe_pico.value = 0
        cena, ncrst, cinc = pin(CENA, out), pin(NCRST, out), pin(CINC, out)
        for p in (cinc, ncrst, cena):
            p(0)
        time.sleep_ms(10)
        ncrst(1)
        time.sleep_ms(10)
        for _ in range(SELECT):
            cinc(1)
            time.sleep_ms(1)
            cinc(0)
            time.sleep_ms(1)
        cena(1)
        return True

    @property
    def mode(self):
        return self._mode

    @mode.setter
    def mode(self, mode):
        # Every mode change makes all pins inputs first, the clock included.
        self._mode = mode
        control = mode == RPMode.ASIC_RP_CONTROL
        self._board.pwm(None)
        keep = self._board.oe & (1 << CENA | 1 << NCRST | 1 << CINC)
        self._board.drive(self._board.out, keep)
        if control:
            self._board.write(UI, 8, 0xFF, enable=True)
            self._board.write(PROJCLK, 1, 1, enable=True)

    def reset_project(self, put_in_reset):
        pin = self._pins.Pin(NPROJECTRST)
        if put_in_reset:
            pin.init(pin.OUT)
            pin(0)
        else:
            pin(1)
            pin.init(pin.IN)

    def clock_project_PWM(self, hz):
        assert self._mode == RPMode.ASIC_RP_CONTROL
        self._board.pwm(hz)

    def clock_project_stop(self):
        self._board.pwm(None)


def readme_files():
    """{name on the board: file in the repository}, from the README's
    `mpremote fs cp` commands."""
    with open(README) as f:
        pairs = re.findall(r'^mpremote fs cp (\S+) :(\S+)$', f.read(), re.M)
    return {name: os.path.join(ROOT, source) for source, name in pairs}


def readme_code(heading):
    """The Python block of one README section, as typed at the REPL."""
    with open(README) as f:
        section = f.read().split('\n## ' + heading, 1)[1].split('\n## ')[0]
    return re.search(r'```python\n(.*?)```', section, re.S).group(1)


@contextlib.contextmanager
def board_files(board, extra_modules=None, extra_paths=()):
    """Import the way the board does: its flat file system comes first, and
    MicroPython's modules are there. The repository's `chameleon` package is
    out of sight meanwhile, because the driver has the same name."""
    before = dict(sys.modules)
    path = list(sys.path)
    names = [n for n in sys.modules if n.split('.')[0] in ('chameleon', 'selftest')]
    folder = tempfile.mkdtemp(prefix='board_')
    patches = board.clock_patches()
    try:
        for name, source in readme_files().items():
            shutil.copy(source, os.path.join(folder, name))
        for name in names:
            del sys.modules[name]
        sys.modules.update(board.modules())
        sys.modules.update(extra_modules or {})
        sys.path[:0] = [folder, *extra_paths]
        for p in patches:
            p.start()
        yield folder
    finally:
        for p in patches:
            p.stop()
        sys.path[:] = path
        for name in set(sys.modules) - set(before):
            if getattr(sys.modules[name], '__file__', None) is None or \
                    str(sys.modules[name].__file__).startswith((folder, *extra_paths)):
                del sys.modules[name]
        sys.modules.update(before)
        shutil.rmtree(folder)


async def run_on_board(board, code, make_tt=None, extra_modules=None, extra_paths=()):
    """Run REPL code with `tt` defined. Returns what it printed, line by line."""
    lines = []

    def show(*args, **_):
        lines.append(' '.join(str(a) for a in args))
        board.dut._log.info('board: %s', lines[-1])

    def session():
        ttboard = {} if make_tt else {
            'ttboard': types.ModuleType('ttboard'),
            'ttboard.mode': types.SimpleNamespace(RPMode=RPMode)}
        with board_files(board, {**ttboard, **(extra_modules or {})}, extra_paths) as folder:
            tt = (make_tt or Tt)(*([folder] if make_tt else [board]))
            for name in readme_files():
                __import__(name[:-3]).print = show
            exec(compile(code, 'repl', 'exec'), {'tt': tt, 'print': show})

    await bridge(session)()
    return lines
