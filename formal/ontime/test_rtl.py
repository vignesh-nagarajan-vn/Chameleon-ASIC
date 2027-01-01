"""Plays runs into the pins of the chip (RTL, Icarus) and writes down what the pins did.

rtl.py starts it: $ONTIME_JOB names a JSON file with a list of runs, $ONTIME_OUT the file for
the results. This file knows nothing about deadlines. It sends the SPI frames it is given, each
SCK edge in the clock it is given, sets the input pads, and records the output pads and MISO.
No signal inside the chip is read or set.

A run, all clocks counted from E, the SCK edge that completes the start command:

    setup    [[address, [word, ...]], ...]  write frames before the start
    start    [address, word], the start command
    phase    E modulo 4, counted from the release of the reset
    inputs   [[clock, ui_in[4:0], uio_in], ...]; the first entry holds from the reset on
    frames   [{"bytes": [...], "first": clock of the first rising SCK edge,
               "hold": {"edge number": clocks SCK stays low longer before this edge},
               "bits": edges of the frame, if it ends early}, ...]
    loop     bits of the uio pads that read back what the chip drives on them, as on a real wire
    end      last clock

The result of a run: "pads" [[clock, uo_out[5:0], uio_out, uio_oe], ...] on each change,
"frames" the MISO bytes of each frame, "setup" the clocks that the setup took.
"""

import json
import os
import time

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer, ValueChange
from cocotb.utils import get_sim_time

PS = 16_666                     # 60 MHz, as in test/test.py
HALF = 6                        # clocks per half period of SCK: 5 MHz
CS_N, SCK, MOSI, MISO = 7, 6, 5, 7
LATE = 2000                     # ps after the clock edge at which inputs change


def edges(frame):
    """The clocks of the rising SCK edges of a frame."""
    c, res = frame['first'], []
    hold = {int(k): v for k, v in frame.get('hold', {}).items()}
    for k in range(frame.get('bits', 8 * len(frame['bytes']))):
        c += hold.get(k, 0)
        res.append(c)
        c += 2 * HALF
    return res


def strokes(frame):
    """[(clock, pin, level)] of one frame, and the clocks at which the host reads MISO."""
    at = edges(frame)
    bits = [b >> 7 - k & 1 for b in frame['bytes'] for k in range(8)]
    res = [(at[0] - HALF, CS_N, 0), (at[0] - HALF, MOSI, bits[0])]
    for k, c in enumerate(at):
        res += [(c, SCK, 1), (c + HALF, SCK, 0)]
        if k + 1 < len(at):
            res.append((c + HALF, MOSI, bits[k + 1]))
    return res + [(at[-1] + 2 * HALF, CS_N, 1)], at


def write_frame(addr, words):
    return [1, addr >> 8, addr & 255] + [w >> s & 255 for w in words for s in (24, 16, 8, 0)]


class Pins:
    """The pins of the chip, with a time axis in clocks. Clock 0 is the one in which the reset ends."""

    def __init__(self, dut):
        self.dut, self.ui, self.zero = dut, 1 << CS_N, 0
        self.pads, self.outside, self.loop = [], 0, 0

    def now(self):
        return int(get_sim_time('ps') - self.zero) // PS

    async def until(self, clock):
        """Just behind the rising edge that begins this clock."""
        wait = self.zero + clock * PS + LATE - get_sim_time('ps')
        assert wait >= 0, 'the clocks of a run go backwards'
        if wait:
            await Timer(wait, unit='ps')

    def wire(self):
        """The uio pads: from outside, and where the chip drives a pad of `loop`, its own level."""
        on = int(self.dut.uio_oe.value) & self.loop if self.loop else 0
        self.dut.uio_in.value = self.outside & ~on | (int(self.dut.uio_out.value) & on if on else 0)

    async def reset(self, inputs, loop):
        dut = self.dut
        self.outside, self.loop = inputs[2], 0
        self.ui = 1 << CS_N | inputs[1]
        dut.ui_in.value, dut.uio_in.value, dut.rst_n.value = self.ui, inputs[2], 0
        for _ in range(8):
            await RisingEdge(dut.clk)
        self.zero = get_sim_time('ps')
        await self.until(0)
        dut.rst_n.value, self.loop = 1, loop

    async def play(self, events, miso):
        """events: (clock, what, ...) in order of time."""
        dut, clock = self.dut, None
        for c, what, a, b in events:
            if c != clock:
                await self.until(c)
                clock = c
            if what == 'miso':
                miso[a].append(int(dut.uo_out.value) >> MISO & 1)
            elif what == 'pin':
                self.ui = self.ui | 1 << a if b else self.ui & ~(1 << a)
                dut.ui_in.value = self.ui
            else:
                self.ui = self.ui & 0xE0 | a
                dut.ui_in.value, self.outside = self.ui, b
                self.wire()

    def note(self, start=False):
        """Writes down the output pads if they changed. The last value in a clock counts."""
        dut, c = self.dut, self.now()
        row = [c, int(dut.uo_out.value) & 63, int(dut.uio_out.value), int(dut.uio_oe.value)]
        if start:
            self.pads = []
        elif self.pads[-1][0] == c:
            self.pads.pop()
        if start or not self.pads or self.pads[-1][1:] != row[1:]:
            self.pads.append(row)
        if self.loop:
            self.wire()

    async def watch(self, signal):
        while True:
            await ValueChange(signal)
            self.note()


def timeline(frames, inputs):
    ev = []
    for n, f in enumerate(frames):
        s, at = strokes(f)
        ev += [(c, 2, 'miso', n, 0) for c in at]
        ev += [(c, 3, 'pin', k, v) for c, k, v in s]
    ev += [(c, 1, 'pads', u, b) for c, u, b in inputs]
    return [(c, w, a, b) for c, _, w, a, b in sorted(ev, key=lambda e: e[:2])]


async def run(pins, job):
    inputs = job['inputs']
    await pins.reset(inputs[0], job['loop'])
    c = 40                      # the first SCK edge of the setup
    setup = []
    for addr, words in job['setup'] + [[job['start'][0], [job['start'][1]]]]:
        setup.append({'bytes': write_frame(addr, words), 'first': c})
        c = edges(setup[-1])[-1] + 6 * HALF
    last = setup.pop()
    await pins.play(timeline(setup, []), [[] for _ in setup])
    e = edges(last)[-1]
    e += (job['phase'] - e) % 4
    last['first'] = e - (edges(last)[-1] - last['first'])
    frames = job['frames']
    got = {n: [] for n in range(len(frames) + 1)}
    pins.note(start=True)
    dut = pins.dut
    tasks = [cocotb.start_soon(pins.watch(s)) for s in (dut.uo_out, dut.uio_out, dut.uio_oe)]
    await pins.play(timeline([dict(f, first=f['first'] + e) for f in frames] + [last],
                             [(a + e, u, b) for a, u, b in inputs[1:]]), got)
    await pins.until(e + job['end'])
    for t in tasks:
        t.cancel()
    pack = lambda bits: [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) // 8 * 8, 8)]
    return {'pads': [[c - e] + v for c, *v in pins.pads], 'frames': [pack(got[n]) for n in range(len(frames))], 'setup': e}


@cocotb.test()
async def runs(dut):
    with open(os.environ['ONTIME_JOB'], encoding='utf-8') as f:
        jobs = json.load(f)
    dut.ena.value = 1
    cocotb.start_soon(Clock(dut.clk, PS, unit='ps').start())
    pins, res = Pins(dut), []
    for job in jobs:
        t = time.monotonic()
        res.append(await run(pins, job))
        res[-1]['seconds'] = round(time.monotonic() - t, 2)
    with open(os.environ['ONTIME_OUT'], 'w', encoding='utf-8') as f:
        json.dump(res, f)
