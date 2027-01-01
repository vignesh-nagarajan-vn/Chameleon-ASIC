"""Records what the chip tests write to the chip. capture.py puts this module
ahead of a test module in COCOTB_TEST_MODULES; it has no tests of its own.

- Every SPI frame that goes through test.Spi is written to the file
  $ONTIME_LOG, one JSON object per line. For test_demoboard_chip, which has a
  bit-banged SPI of its own, the frames are read from the pins.
- To save time, program memory is written and read behind the pins: a word
  that takes 400 clocks over SPI takes none. ONTIME_PINS=1 turns this off.
- A test ends early: $ONTIME_AFTER clocks after the last start of an engine
  that was new to it. It ends as passed, whatever it would have found.
"""
import json
import os

import cocotb
import cocotb._test_manager as _test_manager
import cocotb.regression as regression
from cocotb.triggers import ClockCycles, Timer, ValueChange
from cocotb.utils import get_sim_time

import test
from chameleon import asm, host

AFTER = int(os.environ.get('ONTIME_AFTER', '25000'))     # clocks after the last new start
LONGEST = int(os.environ.get('ONTIME_LONGEST', '200000'))  # clocks after the first start
IDLE = int(os.environ.get('ONTIME_IDLE', '400000'))      # clocks without a start
WIRES = os.environ.get('ONTIME_WIRES') == '1'
PM_WORDS = 1024

PINS = os.environ.get('ONTIME_PINS') == '1'     # program memory through the pins as well
_log = open(os.environ['ONTIME_LOG'], 'w')
_now = {}                # state of the running test


def clocks():
    return round(get_sim_time('ps') / test.CLOCK_PS)


def emit(**event):
    _log.write(json.dumps({'t': clocks() - _now.get('t0', 0), **event}) + '\n')
    _log.flush()


def memory():
    return cocotb.top.user_project.sram.i_SRAM_1P_behavioral_bm_bist.memory


def note(addr, words):
    """A write frame, and what it means for the end of the test."""
    emit(ev='w', addr=addr, words=words)
    if addr < 0x1000:
        _now['news'] = clocks()
    elif addr < 0x1100:
        e, off = divmod(addr - 0x1000, 0x40)
        for k, w in enumerate(words):
            if off + k < 4:
                _now['cfg'][e, off + k] = w
            elif off + k == host.CONTROL and w & host.CTRL_START:
                seen = (e,) + tuple(_now['cfg'].get((e, c)) for c in range(4))
                _now.setdefault('first', clocks())
                if seen not in _now['starts']:
                    _now['starts'].add(seen)
                    _now['news'] = clocks()


_xfer = test.Spi.xfer
_init = test.Spi.__init__


def spi_init(self, dut):
    emit(ev='reset')
    _init(self, dut)


async def xfer(self, out):
    out = list(out)
    addr = out[1] << 8 | out[2] if len(out) > 2 else 0
    count = (len(out) - 3) // 4
    whole = len(out) == 3 + 4 * count
    if out and out[0] == host.CMD_WRITE and count > 0:
        words = [int.from_bytes(bytes(out[3 + 4 * k:7 + 4 * k]), 'big') for k in range(count)]
        note(addr, words)
        if whole and addr + count <= PM_WORDS and not PINS:
            mem = memory()
            for k, w in enumerate(words):
                mem[addr + k].value = w
            await ClockCycles(self.dut.clk, 4)
            return [0] * len(out)
    if out and out[0] == host.CMD_READ and len(out) > 4:
        count = (len(out) - 4) // 4
        if len(out) == 4 + 4 * count and addr + count <= PM_WORDS and not PINS:
            await ClockCycles(self.dut.clk, 4)
            mem, got = memory(), [0] * 4
            for k in range(count):
                v = mem[addr + k].value
                got += (int(v) if v.is_resolvable else 0).to_bytes(4, 'big')
            return got
    return await _xfer(self, out)


test.Spi.__init__ = spi_init
if not WIRES:
    test.Spi.xfer = xfer


async def wires(dut):
    """The writes on HOST_CS_N, HOST_SCK and HOST_MOSI, word by word, because
    a test may keep a frame open to the end."""
    last, bits = 0xFF, ''
    while True:
        await ValueChange(dut.ui_in)
        v = dut.ui_in.value
        v = int(v) if v.is_resolvable else 0x80
        if v & 0x80:
            bits = ''
        elif v & 0x40 and not last & 0x40:
            bits += str(v >> 5 & 1)
            if len(bits) > 24 and len(bits) % 32 == 24 and int(bits[:8], 2) == host.CMD_WRITE:
                addr = int(bits[8:24], 2)
                if not (0x1000 <= addr < 0x1100 and addr % 0x40 == host.TX_FIFO):
                    addr += len(bits) // 32 - 1
                note(addr, [int(bits[-32:], 2)])
        last = v


async def watchdog():
    while True:
        await Timer(1000 * test.CLOCK_PS, unit='ps')
        now = clocks()
        if 'first' in _now:
            over = now - _now['news'] > AFTER or now - _now['first'] > LONGEST
        else:
            over = now - _now['t0'] > IDLE
        if over or len(_now['starts']) > 24:
            emit(ev='end', why='watchdog')
            cocotb.pass_test()


_schedule = regression.RegressionManager._schedule_next_test


def schedule(self):
    _now.clear()
    _now.update(t0=clocks(), cfg={}, starts=set(), news=0, tasks=[])
    emit(ev='test', name=self._test.fullname)
    _schedule(self)
    # A test that failed at once has already called this function for the next one.
    for task in [watchdog()] + ([wires(cocotb.top)] if WIRES else []):
        if _test_manager._current_test is not None and len(_now['tasks']) < 1 + WIRES:
            _now['tasks'].append(cocotb.start_soon(task))
        else:
            task.close()


regression.RegressionManager._schedule_next_test = schedule

_assemble_file = asm.assemble_file


def assemble_file(path, base=0):
    if _now:
        emit(ev='asm', path=os.path.realpath(path), base=base)
    return _assemble_file(path, base)


asm.assemble_file = assemble_file

try:
    import blind_bench
except ImportError:
    blind_bench = None
if blind_bench:
    _bench = blind_bench.Bench.__init__

    def bench_init(self, dut, spi, scale=1, od=(), ties=()):
        emit(ev='bench', scale=scale)
        _bench(self, dut, spi, scale, od, ties)

    blind_bench.Bench.__init__ = bench_init
