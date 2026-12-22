"""Sony SIRC transmitter and receiver through the Tiny Tapeout pins (sealed
list #27).

A frame takes 45 ms, so the test runs 200 times faster: T is 3 us instead of
600 us. The engine divider and the sample rate given to the listed sigrok
decoder are scaled by the same factor."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'ir_sirc'
FOLDER = os.path.join(ROOT, 'programs', 'ir_sirc')
SPEED = 200
T = CLOCK_HZ * 600e-6 / SPEED             # clocks
STEP = 4                                  # clocks per recorded sample
DIV = round(T / 4 / 16 * 256)


async def start(dut, name):
    spi = await reset(dut)
    spi._pin(0, 1)
    prog = asm.assemble_file(os.path.join(FOLDER, name + '.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0), host.cfg_words(prog.config(), DIV))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 40)
    return spi


def tx_word(bits, count, repeats=0):
    return bits | (count - 1) << 20 | repeats << 25


def fields(bits, count):
    """(command, address, extended) of a frame, by the SIRC layout."""
    if count == 15:
        return bits & 127, bits >> 7, None
    return bits & 127, bits >> 7 & 31, bits >> 12 if count == 20 else None


def decoded(samples):
    """(frames as fields() gives them, warnings) from sigrok."""
    frames, warn = [], []
    idle = [1] * 400
    for _, _, (ann, texts) in oracle.decode(SIGROK_ID, idle + samples + idle,
                                            CLOCK_HZ / STEP / SPEED, {'ir': 0},
                                            annotations=True):
        value = texts[-1].split(':')[-1]
        if ann == 4:
            frames.append([int(value, 16), None, None])
        elif ann == 5:
            frames[-1][1] = int(value, 16)
        elif ann == 6:
            frames[-1][2] = int(value, 16)
        elif ann == 8:
            warn.append(texts[0])
    return [tuple(f) for f in frames], warn


def runs(samples):
    """[(level, start, length)] in units of T."""
    out, begin = [], 0
    for k in range(1, len(samples) + 1):
        if k == len(samples) or samples[k] != samples[begin]:
            out.append((samples[begin], begin * STEP / T, (k - begin) * STEP / T))
            begin = k
    return out


def waveform(bits, count):
    """(level, T) pairs of one frame, from the SIRC description."""
    out = [(0, 4), (1, 1)]
    for i in range(count):
        out += [(0, 2 if bits >> i & 1 else 1), (1, 1)]
    return out


async def record_tx(dut, words, frames):
    spi = await start(dut, 'ir_sirc_tx')
    samples = []

    async def record():
        while True:
            await ClockCycles(dut.clk, STEP, rising=False)
            samples.append(int(dut.uo_out.value) & 1)

    task = cocotb.start_soon(record())
    await spi.write(host.engine_addr(0, host.TX_FIFO), words[:2])
    for w in words[2:]:
        while (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 2:
            await ClockCycles(dut.clk, round(4 * T))
        await spi.write(host.engine_addr(0, host.TX_FIFO), [w])
    while sum(1 for level, _, n in runs(samples) if level == 0 and n > 3) < frames:
        await ClockCycles(dut.clk, round(8 * T))
    await ClockCycles(dut.clk, round(68 * T))
    task.cancel()
    return samples


@cocotb.test(skip=oracle is None)
async def chip_ir_sirc_tx(dut):
    """All three lengths queued together, the first with one repeat."""
    rnd = random.Random(27)
    sent = [(0x095, 12), (rnd.getrandbits(15), 15), (0xFFFFF, 20)]
    samples = await record_tx(dut, [tx_word(*sent[0], 1)] + [tx_word(*s) for s in sent[1:]], 4)
    frames, warn = decoded(samples)
    order = [sent[0], sent[0], sent[1], sent[2]]
    assert frames == [fields(*s) for s in order], frames
    assert not warn, warn

    # Every mark and space to 2%, and 45 ms from start to start.
    line = runs(samples)
    if line[0][0]:
        line = line[1:]
    begins = []
    for s in order:
        begins.append(line[0][1])
        for want, (level, _, n) in zip(waveform(*s)[:-1], line):
            assert level == want[0] and abs(n - want[1]) < 0.05, (want, n)
        line = line[2 * s[1] + 2:]
    gaps = [b - a for a, b in zip(begins, begins[1:])]
    assert abs(gaps[0] - 75) < 0.2 and all(74.95 <= g < 76 for g in gaps), gaps


async def send_to_chip(dut, spi, samples, wave):
    done, t = 0, 0.0
    for level, n in wave:
        spi._pin(0, level)
        t += n * T
        while done < round(t):
            step = min(STEP, round(t) - done)
            await ClockCycles(dut.clk, step)
            done += step
            if step == STEP:
                samples.append(level)


async def rx_words(spi):
    count = (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] >> 2 & 3
    return await spi.read(host.engine_addr(0, host.RX_FIFO), count) if count else []


def skewed(wave, delta, scale=1.0):
    """IR receiver modules make marks longer and spaces shorter, or the
    reverse: move every edge pair by delta T, and scale the clock."""
    return [(level, (n - delta if level else n + delta) * scale) for level, n in wave]


@cocotb.test(skip=oracle is None)
async def chip_ir_sirc_rx(dut):
    """All three lengths, with edges moved by a fifth of T and a sender
    clock 5% off, and the shortest gap SIRC allows between frames."""
    rnd = random.Random(72)
    spi = await start(dut, 'ir_sirc_rx')
    samples = []
    cases = [(0x095, 12, 0.0, 1.0), (rnd.getrandbits(15) | 1 << 14, 15, 0.2, 0.95),
             (rnd.getrandbits(20), 20, -0.2, 1.05), (0xFFFFF, 20, 0.0, 1.0),
             (0x000, 12, 0.2, 1.05)]
    for bits, count, delta, scale in cases:
        await send_to_chip(dut, spi, samples, skewed(waveform(bits, count), delta, scale))
        await send_to_chip(dut, spi, samples, [(1, 9)])
        assert await rx_words(spi) == [count << 24 | bits]
    frames, warn = decoded(samples)
    assert frames == [fields(b, n) for b, n, _, _ in cases], frames
    assert not warn, warn


@cocotb.test(skip=oracle is None)
async def chip_ir_sirc_negative(dut):
    """A missing bit, a mark of the wrong length and an extra bit: the chip
    and sigrok both report the frame. Noise is not a frame, and the next
    good frame is received."""
    spi = await start(dut, 'ir_sirc_rx')
    good = waveform(0xA5B, 12)
    short = good[:-2]                               # 11 bits
    long_mark = good[:6] + [(0, 3.4)] + good[7:]    # neither 0 nor 1
    many = waveform(0xFFFFF, 20) + [(0, 1), (1, 1)]
    for bad, want in ((short, 0x8B000000 | 0x25B), (long_mark, 0x80000000),
                      (many, 0x80000000)):
        samples = []
        await send_to_chip(dut, spi, samples, bad + [(1, 9)])
        got = await rx_words(spi)
        assert got == [want], [hex(w) for w in got]
        frames, warn = decoded(samples)
        assert warn and fields(0xA5B, 12) not in frames, (frames, warn)
    await send_to_chip(dut, spi, [], [(0, 1), (1, 2), (0, 7), (1, 3)])
    assert await rx_words(spi) == []
    samples = []
    await send_to_chip(dut, spi, samples, good + [(1, 9)])
    assert await rx_words(spi) == [12 << 24 | 0xA5B]
    assert decoded(samples) == ([fields(0xA5B, 12)], [])
    # One bit read as the other: the decoder's values change.
    flipped = waveform(0xA5B ^ 4, 12)
    samples = []
    await send_to_chip(dut, spi, samples, flipped + [(1, 9)])
    assert await rx_words(spi) == [12 << 24 | 0xA5F]
    assert decoded(samples)[0] != [fields(0xA5B, 12)]
