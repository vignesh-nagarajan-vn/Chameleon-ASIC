"""NEC infrared transmitter and receiver through the Tiny Tapeout pins
(sealed list #10). The clock divider and the sample rate given to sigrok are
both scaled by SPEED, so a 67.5 ms frame takes 135 us of chip time."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'ir_nec'
FOLDER = os.path.join(ROOT, 'programs', 'ir_nec')
SPEED = 500
DIV = 270                      # 135000 (T / 16 at 60 MHz) / SPEED
T = 16 * 4 * DIV / 256         # clocks in one 562.5 us unit: 67.5
STATUS = {'ok': 0x00, 'repeat': 0x01, 'timing': 0x40, 'inverse': 0x80}

# Annotation classes of the decoder.
LEADER, ADDR, ADDR_INV, CMD, CMD_INV, REPEAT, WARN = 5, 6, 7, 8, 9, 10, 12


async def start(dut, spi, engine, name):
    prog = asm.assemble_file(os.path.join(FOLDER, name))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(engine, host.CFG0),
                    host.cfg_words(prog.config(), DIV))
    await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 200)


def writable_samplenum():
    """After a repeat code the decoder assigns self.samplenum, to place one
    annotation. libsigrokdecode allows that: the value holds until the next
    wait(), and the read position does not move. pysigrok 0.4.2 has a
    read-only property and raises. This gives its class the C behaviour; the
    decoder is unchanged."""
    cls = oracle.get_decoder(SIGROK_ID)

    def get(self):
        at, value = getattr(self, '_assigned', (None, None))
        return value if at == self.input.samplenum else self.input.samplenum

    def put(self, value):
        self._assigned = (self.input.samplenum, value)

    cls.samplenum = property(get, put)


def decode(samples, extended=False):
    """(class, value) pairs of the fields, leaders, repeat codes and warnings
    from the sigrok decoder."""
    writable_samplenum()
    out = oracle.decode(SIGROK_ID, samples, CLOCK_HZ / SPEED, {'ir': 0},
                        {'polarity': 'active-low',
                         'extended': 'yes' if extended else 'no'},
                        annotations=True)
    fields = []
    for _, _, (cls, texts) in out:
        if cls in (ADDR, ADDR_INV, CMD, CMD_INV):
            fields.append((cls, int(texts[0].split('0x')[1], 16)))
        elif cls in (LEADER, REPEAT, WARN):
            fields.append((cls, None))
    return fields


def expect_frame(address, command, extended=False):
    if extended:
        head = [(ADDR, address)]
    else:
        head = [(ADDR, address & 0xFF), (ADDR_INV, address >> 8)]
    return [(LEADER, None)] + head + [(CMD, command), (CMD_INV, command ^ 0xFF)]


def edges(samples):
    """(level, start, length) runs."""
    runs, begin = [], 0
    for k in range(1, len(samples) + 1):
        if k == len(samples) or samples[k] != samples[begin]:
            runs.append((samples[begin], begin, k - begin))
            begin = k
    return runs


def frame_units(word):
    """The 32-bit frame as (mark, space) pairs in units of T; the last space
    is open."""
    pairs = [(16, 8)] + [(1, 3 if word >> k & 1 else 1) for k in range(32)]
    return pairs + [(1, None)]


REPEAT_UNITS = [(16, 4), (1, None)]


async def transmit(dut, spi, words, periods):
    """Queue host words and record uo_out[0] for `periods` times 108 ms."""
    samples = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            samples.append(int(dut.uo_out.value) & 1)

    recorder = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 300)
    await spi.write(host.engine_addr(0, host.TX_FIFO), words)
    await ClockCycles(dut.clk, round(periods * 192 * T))
    recorder.cancel()
    return samples


def check_timing(samples, expected):
    """Every mark and space against the standard, one tick of tolerance, and
    108 ms from each start to the next."""
    runs = edges(samples)
    assert runs[0][0] == 1 and runs[-1][0] == 1, 'the line idles high'
    runs = runs[1:]
    starts = []
    for pairs in expected:
        starts.append(runs[0][1])
        for mark, space in pairs:
            level, _, length = runs.pop(0)
            assert level == 0 and abs(length - mark * T) <= 5, (mark, length)
            level, _, length = runs.pop(0)
            if space is not None:
                assert level == 1 and abs(length - space * T) <= 5, (space, length)
    assert not runs, 'extra pulses'
    for a, b in zip(starts, starts[1:]):
        assert abs(b - a - 192 * T) <= 5, (b - a) / T


@cocotb.test(skip=oracle is None)
async def chip_ir_nec_tx(dut):
    """A frame with a repeat code and a second frame queued behind it."""
    spi = await reset(dut)
    await start(dut, spi, 0, 'nec_tx.cham')
    a, b = (0xFB04, 0x08), (0x00FF, 0xF7)
    samples = await transmit(dut, spi, [a[0] | a[1] << 16 | 1 << 24,
                                        b[0] | b[1] << 16], 2.8)
    check_timing(samples, [frame_units(a[0] | a[1] << 16 | (a[1] ^ 0xFF) << 24),
                           REPEAT_UNITS,
                           frame_units(b[0] | b[1] << 16 | (b[1] ^ 0xFF) << 24)])
    assert decode(samples) == (expect_frame(*a) + [(REPEAT, None)] + expect_frame(*b))


@cocotb.test(skip=oracle is None)
async def chip_ir_nec_tx_extended(dut):
    """16-bit addresses at both extremes of the frame length: the period
    stays 108 ms."""
    spi = await reset(dut)
    await start(dut, spi, 0, 'nec_tx.cham')
    rng = random.Random(10)
    frames = [(0xFFFF, rng.randrange(256)), (0x0000, rng.randrange(256))]
    samples = await transmit(dut, spi, [a | c << 16 for a, c in frames], 1.7)
    check_timing(samples, [frame_units(a | c << 16 | (c ^ 0xFF) << 24)
                           for a, c in frames])
    want = []
    for a, c in frames:
        want += expect_frame(a, c, extended=True)
    assert decode(samples, extended=True) == want


async def receive(dut, spi, bursts):
    """Drive each burst of (mark, space) pairs, in units of T, on ui_in[0].
    Returns the RX words and the recorded line."""
    samples, words = [], []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            samples.append(spi.ui & 1)

    recorder = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 300)
    for pairs, gap in bursts:
        for mark, space in pairs:
            spi._pin(0, 0)
            await ClockCycles(dut.clk, round(mark * T))
            spi._pin(0, 1)
            await ClockCycles(dut.clk, round((gap if space is None else space) * T))
        status = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
        level = (status >> 2) & 3
        if level:
            words += await spi.read(host.engine_addr(1, host.RX_FIFO), level)
    recorder.cancel()
    return words, samples


def stretch(pairs, scale, extra):
    """A remote whose clock is off by `scale` behind an IR receiver module
    that makes marks longer by `extra` T and spaces shorter."""
    return [(m * scale + extra, None if s is None else s * scale - extra)
            for m, s in pairs]


async def start_rx(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    await spi.write(host.xbar_in_addr(1), [host.input_selects([host.in_pin_ui(0)])])
    await start(dut, spi, 1, 'nec_rx.cham')
    return spi


@cocotb.test(skip=oracle is None)
async def chip_ir_nec_rx(dut):
    """Frames from fast, slow and stretched senders, a repeat code, and noise
    before a frame. The gap is only 38T, the shortest a 137T frame can have."""
    spi = await start_rx(dut)
    rng = random.Random(26)
    frames = []
    for scale, extra in [(1.0, 0.0), (1.05, 0.2), (0.95, -0.2)]:
        a, c = rng.randrange(256), rng.randrange(256)
        frames.append((a | (a ^ 0xFF) << 8, c, scale, extra))
    bursts, want, words = [], [], []
    for a, c, scale, extra in frames:
        pairs = frame_units(a | c << 16 | (c ^ 0xFF) << 24)
        bursts.append((stretch(pairs, scale, extra), 38))
        want += expect_frame(a, c)
        words.append(a | c << 16)
    bursts.insert(1, (REPEAT_UNITS, 38))
    want[5:5] = [(REPEAT, None)]
    words.insert(1, STATUS['repeat'] << 24)
    bursts.insert(3, ([(2, None)], 40))      # a noise pulse: no word
    got, samples = await receive(dut, spi, bursts)
    assert got == words, [hex(w) for w in got]
    assert decode(samples) == want


@cocotb.test(skip=oracle is None)
async def chip_ir_nec_rx_negative(dut):
    """A wrong inverted command and a frame that breaks off: the chip and
    the decoder both report them, and the next frame is read again."""
    spi = await start_rx(dut)
    a, c = 0x9A65, 0x31
    bad = frame_units(a | c << 16 | (c ^ 0xFF ^ 0x10) << 24)
    broken = frame_units(a | c << 16)[:12] + [(1, None)]
    good = frame_units(a | c << 16 | (c ^ 0xFF) << 24)
    got, samples = await receive(dut, spi, [(bad, 38), (broken, 38), (good, 38)])
    assert got == [a | c << 16 | STATUS['inverse'] << 24, STATUS['timing'] << 24,
                   a | c << 16], [hex(w) for w in got]
    fields = decode(samples)
    assert fields[:6] == (expect_frame(a, c)[:4]
                          + [(CMD_INV, c ^ 0xFF ^ 0x10), (WARN, None)]), fields
    assert fields[-5:] == expect_frame(a, c)
    assert fields[6:-5] == [(LEADER, None), (ADDR, a & 0xFF)], fields


@cocotb.test(skip=oracle is None)
async def chip_ir_nec_tx_negative(dut):
    """The chip's own waveform with one 0 bit of the inverted command turned
    into a 1 by a longer space: decoder and timing check must object."""
    spi = await reset(dut)
    await start(dut, spi, 0, 'nec_tx.cham')
    a, c = 0xBF40, 0x12
    samples = await transmit(dut, spi, [a | c << 16], 0.8)
    pairs = frame_units(a | c << 16 | (c ^ 0xFF) << 24)
    check_timing(samples, [pairs])
    assert decode(samples) == expect_frame(a, c)
    runs = edges(samples)
    bit = 24 + 1                                # command bit 1 is 1: inverse 0
    level, begin, length = runs[1 + 2 * (bit + 1) + 1]
    assert level == 1 and abs(length - T) <= 5
    bad = samples[:begin] + [1] * round(2 * T) + samples[begin:]
    fields = decode(bad)
    assert (WARN, None) in fields and (CMD_INV, c ^ 0xFF ^ 2) in fields, fields
    try:
        check_timing(bad, [pairs])
    except AssertionError:
        pass
    else:
        assert False, 'the timing check passed a corrupted waveform'
