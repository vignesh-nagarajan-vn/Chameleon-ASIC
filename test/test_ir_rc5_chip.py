"""Philips RC-5 transmitter and receiver through the Tiny Tapeout pins (sealed
list #21).

The transmitter runs on engine 0 (uo_out[0]), the receiver on engine 1
(ui_in[0]). The receiver's signal comes from this file, never from the chip. A
half bit is 68 clocks, 784 times faster than the nominal 889 us; the sample
rate given to sigrok is scaled to match."""

import os
import random
import re

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle
from chameleon import asm, host

SIGROK_ID = 'ir_rc5'
FOLDER = os.path.join(ROOT, 'programs', 'ir_rc5')
DIV = 0x110
HALF = 16 * 4 * DIV / 256            # clocks per half bit
STEP = 2                             # clocks per sample
RATE = HALF / STEP / (0.00178 / 2)   # samples per second as sigrok sees them


async def load(spi, engine, name, base):
    prog = asm.assemble_file(os.path.join(FOLDER, name), base=base)[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(engine, host.CFG0),
                    host.cfg_words(prog.config(), DIV, out_right=False, in_right=False))
    await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])


async def record(dut, samples):
    while True:
        await ClockCycles(dut.clk, STEP, rising=False)
        samples.append(int(dut.uo_out.value) & 1)


def word(toggle, address, command, repeats=0):
    """RC-5 fields; commands 64 to 127 are extended RC-5 (S2 = 0)."""
    s2 = int(command < 64)
    return repeats << 24 | s2 << 12 | toggle << 11 | address << 6 | command & 63


def sigrok(samples, protocol='extended'):
    """[(start sample, toggle, address, command)] of every frame."""
    out = []
    for s, _, (row, texts) in oracle.decode(SIGROK_ID, samples, RATE, {'ir': 0},
                                            {'protocol': protocol}, annotations=True):
        if row == 1:
            out.append([s])
        elif row in (3, 4):
            out[-1].append(int(row == 4))
        elif row in (5, 6) and not texts[0].startswith('CMD[6]'):
            out[-1].append(int(re.match(r'(?:Address|Command): (\d+) ', texts[0])[1]))
    return [tuple(f) for f in out]


def half_bits(value, bits=14):
    """Line levels of a frame, two per bit: 1 is space (1) then mark (0)."""
    return [v for k in reversed(range(bits)) for v in ((value >> k & 1), 1 - (value >> k & 1))]


@cocotb.test(skip=oracle is None)
async def chip_rc5_send(dut):
    """Keys queued together, one of them held for a second frame; standard
    and extended commands. Checks sigrok's fields, every half bit on the pin
    and the 64 bit times from frame to frame."""
    rng = random.Random(5)
    spi = await reset(dut)
    samples = []
    await load(spi, 0, 'rc5_tx.cham', 0)
    await ClockCycles(dut.clk, 100)
    cocotb.start_soon(record(dut, samples))
    keys = [(0, 0, 0, 0), (1, 31, 127, 1), (0, 5, 35, 0),
            (1, rng.randrange(32), rng.randrange(128), 0)]
    await spi.write(host.engine_addr(0, host.TX_FIFO), [word(*k) for k in keys[:2]])
    await ClockCycles(dut.clk, round(130 * HALF))
    await spi.write(host.engine_addr(0, host.TX_FIFO), [word(*keys[2])])
    await ClockCycles(dut.clk, round(250 * HALF))
    await spi.write(host.engine_addr(0, host.TX_FIFO), [word(*keys[3])])
    await ClockCycles(dut.clk, round(180 * HALF))
    assert (await spi.read(host.global_addr(host.G_HOST_STATUS)))[0] == 0, 'TX_DROP'
    frames = [k[:3] for k in keys for _ in range(k[3] + 1)]
    got = sigrok(samples)
    assert [f[1:] for f in got] == frames, got
    standard = sigrok(samples, 'standard')
    assert [f[1:] for f in standard] == [(t, a, c & 63) for t, a, c in frames]

    # The start of each frame is half a bit before its first mark.
    half = HALF / STEP
    starts, k = [], 0
    while 0 in samples[k:]:
        starts.append(samples.index(0, k) - half)
        k = round(starts[-1] + 40 * half)
    assert len(starts) == len(frames)
    for start, frame in zip(starts, frames):
        want = half_bits(1 << 13 | word(*frame)) + [1] * 20
        got = [samples[round(start + (i + f) * half)] for i in range(48) for f in (0.1, 0.5, 0.9)]
        assert got == [v for v in want for _ in range(3)], frame
    gaps = [(b - a) / half / 2 for a, b in zip(starts, starts[1:])]
    assert all(63.9 < g < 64.3 for g in gaps), gaps
    assert abs(gaps[1] - 64) < 0.05, 'the repeated frame'


async def receiver(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    await load(spi, 1, 'rc5_rx.cham', 0x80)
    await spi.write(host.xbar_in_addr(1), [host.input_selects([host.in_pin_ui(0)])])
    await ClockCycles(dut.clk, round(6 * HALF))
    return spi


async def send(dut, spi, levels, speed=1.0, idle=12):
    for v in list(levels) + [1] * idle:
        spi._pin(0, v)
        await ClockCycles(dut.clk, round(HALF * speed))


async def read(spi):
    level = ((await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2) & 3
    return await spi.read(host.engine_addr(1, host.RX_FIFO), level) if level else []


@cocotb.test()
async def chip_rc5_receive(dut):
    """Random frames from senders that are up to 12 % off, two seeds."""
    spi = await receiver(dut)
    for seed in (1, 2):
        rng = random.Random(seed)
        for speed in (1.0, 0.88, 1.12):
            sent = [1 << 13 | rng.randrange(1 << 13) for _ in range(2)]
            for frame in sent:
                await send(dut, spi, half_bits(frame), speed)
            got = await read(spi)
            assert got == sent, (speed, [hex(w) for w in got], [hex(w) for w in sent])


@cocotb.test(skip=oracle is None)
async def chip_rc5_negative(dut):
    """The receiver flags a bit without an edge, a frame cut short and a frame
    that is too long, and reads the next frame. In the transmitter's waveform
    a swapped bit changes sigrok's command and a missing edge loses the
    frame."""
    spi = await receiver(dut)
    good = 1 << 13 | word(1, 12, 77)
    flat = half_bits(good)
    flat[14] = flat[15]                          # bit 7 from the start
    # The bits read: the first 7 or 8 and one sample, or the whole frame.
    for levels, drop, read_so_far in ((flat, 1, good >> 7), (half_bits(good)[:16], 1, good >> 6),
                                      (half_bits(good << 1 | 1, 15), 0, good),
                                      (half_bits(good << 1, 15), 0, good)):
        await send(dut, spi, levels)
        await send(dut, spi, half_bits(good))
        got = await read(spi)
        assert len(got) == 2 and got[1] == good, [hex(w) for w in got]
        assert got[0] >> 15 == 1 and (got[0] & 0x3FFF) >> drop == read_so_far, hex(got[0])

    await load(spi, 0, 'rc5_tx.cham', 0)
    await ClockCycles(dut.clk, 100)
    samples = []
    recorder = cocotb.start_soon(record(dut, samples))
    await spi.write(host.engine_addr(0, host.TX_FIFO), [word(0, 9, 33)])
    await ClockCycles(dut.clk, round(40 * HALF))
    recorder.cancel()
    assert [f[1:] for f in sigrok(samples)] == [(0, 9, 33)]
    half = HALF / STEP
    start = samples.index(0) - half

    def patch(bit, levels):
        a, m, b = (round(start + (2 * bit + i) * half) for i in range(3))
        return samples[:a] + [levels[0]] * (m - a) + [levels[1]] * (b - m) + samples[b:]
    assert [f[1:] for f in sigrok(patch(13, (0, 1)))] == [(0, 9, 32)]
    assert sigrok(patch(10, (1, 1))) == []
