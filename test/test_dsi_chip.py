"""DSI lighting interface through the Tiny Tapeout pins (sealed list #31): the
controller, and the gear against a bit-banged controller. Frame of
Tridonic's DSI V2.0, from search extracts (README): line bits of 833
us +-10 %, start 1, each data bit followed by its complement (MSB first), 4 stop bits 0, and 5 ms of settling time.

A frame takes 22.5 ms, so the tests run SPEED times faster: the divider is
SPEED times smaller, and the decoder gets a sample rate SPEED times lower."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'dsi'
FOLDER = os.path.join(ROOT, 'programs', 'dsi')
SPEED = 100
STEP = 4                                    # clocks for each sample
RATE = CLOCK_HZ / STEP / SPEED              # samples per nominal second
BIT = RATE / 1200                           # samples per line bit
START = 0
DIV_TX, DIV_RX = 0x61A80 // SPEED, 0x30D40 // SPEED


async def start(dut, name, div, **cfg):
    """Load a program into engine 1 (pin 0 is uio[0], input 0 is ui_in[0])."""
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(FOLDER, name + '.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(1, host.CFG0), host.cfg_words(prog.config(), div, **cfg))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    return spi


def frame(level):
    """The 21 line bits."""
    data = [(level >> k) & 1 for k in range(7, -1, -1)]
    return [1] + [v for b in data for v in (b, 1 - b)] + [0] * 4


def decoded(samples):
    """sigrok: (start bit, raw data byte) for each frame. The decoder takes the
    idle line bit before the start bit and the start bit as one Manchester
    bit. Low then high is a 0 in DSI, so a good start bit reads START = 0."""
    out, first = [], None
    for _, _, (ann, texts) in oracle.decode(SIGROK_ID, samples, RATE, {'dsi': 0},
                                            {'polarity': 'active-high'}, annotations=True):
        if ann != 3:
            continue
        name, value = texts[0].split(': ')
        if name == 'Startbit':
            first = int(value)
        else:
            out.append((first, int(value, 16)))
    return out


async def send(dut, levels, clocks):
    """Run the controller and record its pin."""
    spi = await start(dut, 'dsi_controller', DIV_TX, out_right=False, pull_bits=8)
    samples = []

    async def record():
        while True:
            await ClockCycles(dut.clk, STEP, rising=False)
            assert int(dut.uio_oe.value) & 1
            samples.append(int(dut.uio_out.value) & 1)

    await ClockCycles(dut.clk, 100)
    task = cocotb.start_soon(record())
    await ClockCycles(dut.clk, round(3 * BIT) * STEP)
    queue = list(levels)
    while queue:
        room = 2 - ((await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] & 3)
        if room:
            await spi.write(host.engine_addr(1, host.TX_FIFO), queue[:room])
            queue = queue[room:]
    await ClockCycles(dut.clk, clocks)
    task.cancel()
    return samples


@cocotb.test(skip=oracle is None)
async def chip_dsi_controller(dut):
    """Six queued levels: every edge, the settling time and sigrok's values."""
    rng = random.Random(31)
    levels = [0x00, 0xFF, 0x55] + [rng.randrange(256) for _ in range(3)]
    # The last three words are still waiting when the queue is empty.
    samples = await send(dut, levels, round(3.3 * 27 * BIT) * STEP)
    assert decoded(samples) == [(START, v) for v in levels]
    at = samples.index(1)
    for v in levels:
        edges = [at + k * BIT for k, (a, b) in enumerate(zip([0] + frame(v), frame(v))) if a != b]
        got = [samples[round(at + (k + 0.5) * BIT)] for k in range(21)]
        assert got == frame(v), (v, got)
        moves = [k for k in range(at, at + round(21 * BIT)) if samples[k] != samples[k - 1]]
        assert len(moves) == len(edges)
        assert all(abs(m - e) <= 2 for m, e in zip(moves, edges)), (moves, edges)
        end = at + round(21 * BIT)
        following = samples.index(1, end) if 1 in samples[end:] else None
        if v is levels[-1] and following is None:
            break
        assert (following - end) / RATE >= 0.005, 'settling time'
        at = following
    assert not samples[-1]


async def gear(dut, frames):
    """Send [(line bits, line bit length factor)] to the gear program, each
    with the settling time after it. Returns the RX words and the samples."""
    spi = await start(dut, 'dsi_gear', DIV_RX, in_right=False)
    samples, got = [], []

    async def record():
        while True:
            await ClockCycles(dut.clk, STEP, rising=False)
            samples.append(spi.ui & 1)

    cocotb.start_soon(record())
    await ClockCycles(dut.clk, round(4 * BIT) * STEP)
    for line, scale in frames:
        for b in line:
            spi._pin(0, b)
            await ClockCycles(dut.clk, round(BIT * STEP * scale))
        spi._pin(0, 0)
        await ClockCycles(dut.clk, round(6 * BIT * STEP))
        level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2 & 3
        got.append(await spi.read(host.engine_addr(1, host.RX_FIFO), level) if level else [])
    return got, samples


@cocotb.test(skip=oracle is None)
async def chip_dsi_gear(dut):
    """Levels at the nominal rate and at both ends of the 10 % tolerance."""
    rng = random.Random(313)
    levels = [0xFF, 0x00] + [rng.randrange(256) for _ in range(3)]
    got, samples = await gear(dut, [(frame(v), s) for v, s in
                                    zip(levels, (1, 1, 1, 0.9, 1.1))])
    assert got == [[v] for v in levels]
    assert decoded(samples)[:3] == [(START, v) for v in levels[:3]]


@cocotb.test(skip=oracle is None)
async def chip_dsi_gear_negative(dut):
    """A data bit without its edge (line high, then line low), a missing stop
    bit and a short pulse: the first three give 0x100, the pulse gives nothing, and the good frames between
    them still arrive. sigrok does not read the first frame's level either."""
    good, bad = 0xC5, 0x3A
    no_edge = frame(bad)
    no_edge[8] = 1                          # second half of the fourth bit
    low_edge = frame(bad)
    low_edge[4] = 0                         # second half of the second bit
    no_stop = frame(bad)
    no_stop[18] = 1
    got, samples = await gear(dut, [(no_edge, 1), (frame(good), 1), (low_edge, 1),
                                    (no_stop, 1), ([1], 0.2), (frame(good ^ 0xFF), 1)])
    assert got == [[0x100], [good], [0x100], [0x100], [], [good ^ 0xFF]], got
    assert (START, bad) not in decoded(samples[:round(27 * BIT)])


@cocotb.test(skip=oracle is None)
async def chip_dsi_negative(dut):
    """The checks on the controller can fail: a bit swapped in the recording
    changes sigrok's value, and a lost edge loses the frame."""
    level = 0x96
    samples = await send(dut, [level], round(24 * BIT) * STEP)
    assert decoded(samples) == [(START, level)]
    at = samples.index(1)
    a, m, b = (round(at + k * BIT) for k in (5, 6, 7))      # the third data bit
    swapped = samples[:a] + [1 - s for s in samples[a:b]] + samples[b:]
    assert decoded(swapped) == [(START, level ^ 0x20)]
    # The bit is a 0, low then high. Without its edge and with the line low,
    # sigrok drops the frame. (With the line high it still reads a 0.)
    lost = samples[:m - 3] + [0] * (b - m + 3) + samples[b:]
    assert decoded(lost) == []
