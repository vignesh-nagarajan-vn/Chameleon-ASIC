"""SAMSUNG infrared remote, protocol 3 of the IRMP library, through the Tiny Tapeout pins (public draw #37).
The judge is sigrok's decoder ir_irmp with the native IRMP library that it calls (scripts/irmp.sh builds it).

The clock divider and the sample rate given to sigrok are both scaled by SPEED: a frame of 60 ms takes 240 us."""

import ctypes
import os
import subprocess

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle
from draw_bench import SKEW, rng
from chameleon import asm, host

SIGROK_ID = 'ir_irmp'
FOLDER = os.path.join(ROOT, 'programs', 'ir_irmp')
SPEED = 250
DIV = 384                      # 96000 (25 us at 60 MHz) / SPEED
TICK = 4 * DIV / 256           # clocks in 25 us: 6
RATE = 40000 * 6               # of the samples, one for each clock: IRMP needs a multiple of 20 kHz
MARK, ZERO, ONE, LONG = 22, 20, 60, 180
OK, INVERSE, TIMING = 0, 8 << 28, 4 << 28


def library():
    """Loads IRMP under the name that the decoder asks for. None without a compiler or a network."""
    if oracle is None:
        return None
    try:
        path = subprocess.run([os.path.join(ROOT, 'scripts', 'irmp.sh')], check=True,
                              capture_output=True, text=True).stdout.strip()
        return ctypes.CDLL(path, ctypes.RTLD_GLOBAL)
    except (OSError, subprocess.CalledProcessError):
        return None


IRMP = library()


def decode(samples):
    """[(address, ID, command, repeated)] of the frames that IRMP takes for SAMSUNG. Any other protocol fails."""
    out = oracle.decode(SIGROK_ID, samples, RATE, {'ir': 0}, {'polarity': 'active-low'}, annotations=True)
    frames = []
    for _, _, (_, texts) in out:
        fields = dict(f.split(': ') for f in texts[0].split(', ') if ': ' in f)
        address, command = int(texts[0].split('Address 0x')[1][:4], 16), int(fields['Command'], 16)
        assert fields['Protocol'].startswith('SAMSUNG (3)'), texts[0]
        frames.append((address, command >> 8, command & 0xFF, fields['Flags'] == 'repeat'))
    return frames


def refused(samples):
    """IRMP gives no frame for this line. When it has read all bits and the inverted command is wrong, the library
    says "no data", and the decoder does not look at that: it reads the empty result and stops with this error.
    (After a good frame in the same recording it would show that one again, so each bad line is decoded alone.)"""
    try:
        return decode(samples) == []
    except AttributeError as e:
        return str(e) == "'NoneType' object has no attribute 'decode'"


def word(address, ident, command):
    return address | ident << 16 | command << 20


def units(address, ident, command, inverse=None):
    """The frame as (mark, space) pairs in ticks of 25 us. The last space is open."""
    inverse = command ^ 0xFF if inverse is None else inverse
    bit = lambda value, n: [(MARK, ONE if value >> k & 1 else ZERO) for k in range(n)]
    return ([(LONG, LONG)] + bit(address, 16) + [(MARK, LONG)] + bit(ident, 4) + bit(command, 8)
            + bit(inverse, 8) + [(MARK, None)])


def runs_of(samples):
    """(level, start, length) runs."""
    out, begin = [], 0
    for k in range(1, len(samples) + 1):
        if k == len(samples) or samples[k] != samples[begin]:
            out.append((samples[begin], begin, k - begin))
            begin = k
    return out


async def start(dut, spi, engine, name):
    prog = asm.assemble_file(os.path.join(FOLDER, name))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(engine, host.CFG0), host.cfg_words(prog.config(), DIV))
    await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 200)


async def transmit(dut, spi, words):
    """Queue host words, two at a time, and record uo_out[0] until all are out."""
    samples = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            samples.append(int(dut.uo_out.value) & 1)

    recorder = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 300)
    for w in words:
        while (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3 == 2:
            await ClockCycles(dut.clk, 200)
        await spi.write(host.engine_addr(0, host.TX_FIFO), [w])
    await ClockCycles(dut.clk, round(3 * 4100 * TICK))
    recorder.cancel()
    return samples


def check_timing(samples, frames):
    """Every mark and space within one tick of the numbers in the library's table, and 25 ms of silence or more
    between two frames."""
    runs = runs_of(samples)
    assert runs[0][0] == 1 and runs[-1][0] == 1, 'the line idles high'
    runs = runs[1:]
    for pairs in frames:
        for mark, space in pairs:
            level, _, length = runs.pop(0)
            assert level == 0 and abs(length - mark * TICK) <= TICK, (mark, length)
            level, _, length = runs.pop(0)
            if space is None:
                assert length >= 1000 * TICK - TICK, ('gap', length)
            else:
                assert level == 1 and abs(length - space * TICK) <= TICK, (space, length)
    assert not runs, 'extra pulses'


@cocotb.test(skip=IRMP is None)
async def chip_ir_irmp_tx(dut):
    """Four frames queued back to back: random ones, the shortest and the longest address, and one sent twice."""
    spi = await reset(dut)
    await start(dut, spi, 0, 'samsung_tx.cham')
    r = rng('ir_irmp tx')
    frames = [(r.randrange(1 << 16), r.randrange(16), r.randrange(256)), (0x0000, 0x0, 0x00), (0xFFFF, 0xF, 0xFF)]
    frames.append(frames[-1])
    samples = await transmit(dut, spi, [word(*f) for f in frames])
    check_timing(samples, [units(*f) for f in frames])
    got = decode(samples)
    assert got == [(*f, k == 3) for k, f in enumerate(frames)], got


async def receive(dut, spi, bursts, gap=1000):
    """Drive bursts of (mark, space) pairs in ticks on ui_in[0], with a clock that is off by DRAW_SKEW. Returns the RX words and the recorded line."""
    samples, words = [], []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            samples.append(spi.ui & 1)

    recorder = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 300)
    for pairs in bursts:
        for mark, space in pairs:
            spi._pin(0, 0)
            await ClockCycles(dut.clk, round(mark * TICK * (1 + SKEW)))
            spi._pin(0, 1)
            await ClockCycles(dut.clk, round((gap if space is None else space) * TICK * (1 + SKEW)))
        level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2 & 3
        if level:
            words += await spi.read(host.engine_addr(1, host.RX_FIFO), level)
    recorder.cancel()
    return words, samples


def stretch(pairs, scale, extra):
    """A remote whose clock is off by `scale`, behind a receiver module that makes marks `extra` ticks longer."""
    return [(m * scale + extra, None if s is None else s * scale - extra) for m, s in pairs]


async def start_rx(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    await spi.write(host.xbar_in_addr(1), [host.input_selects([host.in_pin_ui(0)])])
    await start(dut, spi, 1, 'samsung_rx.cham')
    return spi


@cocotb.test(skip=IRMP is None)
async def chip_ir_irmp_rx(dut):
    """Senders at the right rate, 5% fast and 5% slow, with marks up to 0.1 ms too long or too short, a noise pulse
    between two frames, and the frame that has the most ones."""
    spi = await start_rx(dut)
    r = rng('ir_irmp rx')
    frames, bursts = [], []
    for scale, extra in [(1, 0), (1.05, 4), (.95, -4), (1.05, -4), (.95, 4)]:
        frames.append((r.randrange(1 << 16), r.randrange(16), r.randrange(256)))
        bursts.append(stretch(units(*frames[-1]), scale, extra))
    frames.append((0xFFFF, 0xF, 0xFF))
    bursts.append(units(*frames[-1]))
    bursts.insert(2, [(30, None)])
    got, samples = await receive(dut, spi, bursts)
    assert got == [word(*f) for f in frames], [hex(w) for w in got]
    assert [f[:3] for f in decode(samples)] == frames


@cocotb.test(skip=IRMP is None)
async def chip_ir_irmp_rx_negative(dut):
    """A wrong inverted command, a frame that breaks off, a frame without the sync space and one with a bit too many.
    The chip reports each, and reads the next good frame. IRMP refuses the first two and reads the last. The frame
    without the sync space is another protocol for IRMP, and it does not look for a bit too many."""
    spi = await start_rx(dut)
    r = rng('ir_irmp rx negative')
    a, i, c = r.randrange(1 << 16), r.randrange(16), r.randrange(256)
    good = units(a, i, c)
    bad = units(a, i, c, inverse=c ^ 0xFF ^ 1 << r.randrange(8))
    broken = good[:r.randrange(3, 30)] + [(MARK, None)]
    no_sync = good[:17] + [(MARK, ZERO)] + good[18:]
    long = good[:-1] + [(MARK, ZERO), (MARK, None)]
    got, _ = await receive(dut, spi, [bad, broken, no_sync, long, good])
    assert got == [word(a, i, c) | INVERSE, TIMING, TIMING, TIMING, word(a, i, c)], [hex(w) for w in got]

    def line(burst):
        out = [1] * 3000
        for mark, space in burst:
            out += [0] * round(mark * TICK) + [1] * round((3000 if space is None else space) * TICK)
        return out
    assert refused(line(bad)) and refused(line(broken))
    assert not refused(line(good)) and decode(line(good)) == [(a, i, c, False)]


@cocotb.test(skip=IRMP is None)
async def chip_ir_irmp_tx_negative(dut):
    """The chip's own waveform with one 0 bit of the command turned into a 1 by a longer space: IRMP and the timing
    check both refuse it. The waveform as it was passes both."""
    spi = await reset(dut)
    await start(dut, spi, 0, 'samsung_tx.cham')
    r = rng('ir_irmp tx negative')
    a, i, bit = r.randrange(1 << 16), r.randrange(16), r.randrange(8)
    c = r.randrange(256) & ~(1 << bit)
    samples = await transmit(dut, spi, [word(a, i, c)])
    check_timing(samples, [units(a, i, c)])
    assert decode(samples) == [(a, i, c, False)]
    level, begin, length = runs_of(samples)[1 + 2 * (1 + 16 + 1 + 4 + bit) + 1]
    assert level == 1 and abs(length - ZERO * TICK) <= TICK
    bad = samples[:begin] + [1] * round((ONE - ZERO) * TICK) + samples[begin:]
    assert refused(bad) and not refused(samples)
    try:
        check_timing(bad, [units(a, i, c)])
    except AssertionError:
        return
    assert False, 'the timing check passed a corrupted waveform'
