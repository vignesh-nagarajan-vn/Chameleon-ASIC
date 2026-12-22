# SPDX-License-Identifier: Apache-2.0
"""Shared parts of the independent firmware tests (test_indep_*_chip.py).

These tests were written from the protocol standards and the README of each
program, by a session that did not open the programs or the first tests
(docs/firmware-verification.md). Every test prints its seed. Two environment
variables make a run longer or different:

    INDEP_SEED=<n>    the seed (default 1)
    INDEP_SCALE=<n>   multiplies the number of random cases (default 0.2, about
                      three minutes a module on Icarus). From 1 up the tests
                      marked SHORT run too. docs/firmware-verification.md has
                      the results of runs at 5 to 26
"""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, First, Timer, ValueChange
from cocotb.utils import get_sim_time

from test import CLOCK_PS, CS_N, GATES, ROOT, Spi, asm, host  # noqa: F401

SEED = int(os.environ.get('INDEP_SEED', '1'))
SCALE = float(os.environ.get('INDEP_SCALE', '0.2'))
SHORT = SCALE < 1
_tasks = []


def cases(n):
    """Number of random cases. Gate level runs take a tenth."""
    return max(1, round(n * SCALE * (0.1 if GATES else 1)))


def seeded(dut, name):
    dut._log.info('%s: seed %d, scale %g', name, SEED, SCALE)
    return random.Random('%s %d' % (name, SEED))


def spawn(coro):
    """start_soon, ended by the next reset of the same test."""
    _tasks.append(cocotb.start_soon(coro))
    return _tasks[-1]


async def reset(dut):
    """Reset the chip. Ends the clock and the partners of an earlier reset."""
    while _tasks:
        _tasks.pop().cancel()
    _tasks.append(Clock(dut.clk, CLOCK_PS, unit='ps'))
    _tasks[0].start()
    _tasks[0].cancel = _tasks[0].stop
    dut.ena.value = 1
    dut.ui_in.value = 1 << CS_N
    dut.uio_in.value = 0xFF
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 10)
    return Spi(dut)


def program(name, base=0, index=0):
    return asm.assemble_file(os.path.join(ROOT, 'programs', name), base)[index]


async def load(spi, engine, prog, div, **cfg):
    """Write a program and its engine configuration. Does not start it."""
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(engine, host.CFG0),
                    host.cfg_words(prog.config(), div, **cfg))


async def start(spi, engine):
    await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])


async def levels(spi, engine):
    """(TX level, RX level) of an engine's FIFOs."""
    s = (await spi.read(host.engine_addr(engine, host.FIFO_STATUS)))[0]
    return s & 3, s >> 2 & 3


async def pop(spi, engine):
    """Every word now in the RX FIFO."""
    n = (await levels(spi, engine))[1]
    return await spi.read(host.engine_addr(engine, host.RX_FIFO), n) if n else []


async def push(spi, engine, word):
    while (await levels(spi, engine))[0] > 1:
        pass
    await spi.write(host.engine_addr(engine, host.TX_FIFO), [word])


async def wait_pop(spi, engine, tries=400):
    """The next word from the RX FIFO; None after `tries` empty looks."""
    for _ in range(tries):
        if (await levels(spi, engine))[1]:
            return (await spi.read(host.engine_addr(engine, host.RX_FIFO)))[0]
    return None


class Pads:
    """The board around uio[7:0]: open-drain nets with pull-ups. A net joins
    pins; the net is low when the chip or a partner pulls it low."""

    def __init__(self, dut, nets, pushpull=()):
        self.dut = dut
        self.nets = nets                      # name: list of uio numbers
        self.pull = {n: {} for n in nets}     # name: {partner: 1 pulls low}
        self.level = {n: 1 for n in nets}
        self.watch = []                       # callbacks (name, level)
        self.history = {n: [(0, 1)] for n in nets}      # (time, level)
        self.driven = {n: [(0, False)] for n in nets}   # (time, chip pulls low)
        self.word = 0xFF
        dut.uio_in.value = 0xFF

    def chip(self, pin):
        """Level the chip puts on a pin; None when it does not drive it."""
        oe, out = self.dut.uio_oe.value, self.dut.uio_out.value
        if not (int(oe) >> pin) & 1:
            return None
        return (int(out) >> pin) & 1

    def chip_low(self, net):
        return any(self.chip(p) == 0 for p in self.nets[net])

    def drove(self, net, t0, t1):
        """True if the chip pulled the net low at any time in t0..t1."""
        log = self.driven[net]
        ends = [t for t, _ in log[1:]] + [now_ps()]
        return any(low and t < t1 and e > t0 for (t, low), e in zip(log, ends))

    def lows(self, net, since):
        """[(start, length)] of the low times of a net that end after `since`."""
        log = self.history[net] + [(now_ps(), 1)]
        return [(t, e - t) for (t, v), (e, _) in zip(log, log[1:]) if v == 0 and e > since]

    def update(self):
        word = self.word
        changed = []
        for n, pins in self.nets.items():
            low = self.chip_low(n)
            if low != self.driven[n][-1][1]:
                self.driven[n].append((now_ps(), low))
            v = 0 if low or any(self.pull[n].values()) else 1
            if v != self.level[n]:
                self.level[n] = v
                self.history[n].append((now_ps(), v))
                changed.append(n)
            for p in pins:
                word = word | 1 << p if v else word & ~(1 << p)
        if word != self.word:
            self.word = word
            self.dut.uio_in.value = word
        for n in changed:
            for f in self.watch:
                f(n, self.level[n])

    def set(self, net, who, level):
        self.pull[net][who] = not level
        self.update()

    async def run(self):
        self.update()
        while True:
            await First(ValueChange(self.dut.uio_out), ValueChange(self.dut.uio_oe))
            self.update()


async def ps(t):
    if t >= 1:
        await Timer(round(t), 'ps')


def now_ps():
    return round(get_sim_time('ps'))


def sampled(history, start, end, step):
    """The level of a net every `step` ps from `start` to `end`."""
    out, k = [], 0
    for t in range(start, end, step):
        while k + 1 < len(history) and history[k + 1][0] <= t:
            k += 1
        out.append(history[k][1])
    return out
