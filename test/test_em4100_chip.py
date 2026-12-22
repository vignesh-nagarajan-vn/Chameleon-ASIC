"""EM4100 RFID tag and reader through the Tiny Tapeout pins (sealed list #37).

The tag runs on engine 0 (uo_out[0]), the reader on engine 1 (ui_in[0]). The
reader's signal comes from this file, never from the chip. Rates against 64
clocks of a 125 kHz field per bit (512 us): the tag 240 times, the reader 120
times faster; the sample rate given to sigrok is scaled to match."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle
from chameleon import asm, host

SIGROK_ID = 'em4100'
FOLDER = os.path.join(ROOT, 'programs', 'em4100')
DIV = 0x100
TAG_BIT = 32 * 4                     # clocks
READ_BIT = 64 * 4
STEP = 4                             # clocks per sample
RATE = TAG_BIT / STEP / 512e-6       # samples per second as sigrok sees them
ROW_ERROR, COLUMN_ERROR, TAG = 5, 7, 9


def frame(tag):
    """The 64 bits of the EM4100 data sheet for a 40-bit number."""
    nibbles = [tag >> k & 15 for k in range(36, -1, -4)]
    bits = [1] * 9
    for n in nibbles:
        row = [n >> k & 1 for k in (3, 2, 1, 0)]
        bits += row + [sum(row) % 2]
    return bits + [sum(n >> k & 1 for n in nibbles) % 2 for k in (3, 2, 1, 0)] + [0]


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


def sigrok(samples):
    """(tags, number of row errors, number of column errors)"""
    out = [d for _, _, d in oracle.decode(SIGROK_ID, samples, RATE, {'data': 0},
                                          {'datarate': 64}, annotations=True)]
    return ([int(d[1][0].split()[1], 16) for d in out if d[0] == TAG],
            sum(d[0] == ROW_ERROR for d in out), sum(d[0] == COLUMN_ERROR for d in out))


def line_bits(samples, start, count):
    """Manchester bits from sample start, both halves checked three times."""
    bits = []
    for k in range(count):
        got = [samples[round(start + (k + f) * TAG_BIT / STEP)]
               for f in (0.05, 0.25, 0.45, 0.55, 0.75, 0.95)]
        assert got in ([0, 0, 0, 1, 1, 1], [1, 1, 1, 0, 0, 0]), (k, got)
        bits.append(got[0])
    return bits


@cocotb.test(skip=oracle is None)
async def chip_em4100_tag(dut):
    """Three tags one after the other, each frame repeated without a gap."""
    rng = random.Random(4100)
    spi = await reset(dut)
    await load(spi, 0, 'em4100_tag.cham', 0)
    await ClockCycles(dut.clk, 100)
    samples = []
    cocotb.start_soon(record(dut, samples))
    tags = [rng.randrange(1 << 40), 0xFFFFFFFFFF, 0x0600000001]
    for tag, frames in zip(tags, (2.5, 2, 2.3)):
        await spi.write(host.engine_addr(0, host.TX_FIFO), [tag >> 32, tag & 0xFFFFFFFF])
        await ClockCycles(dut.clk, round(frames * 64 * TAG_BIT))
    got, row_errors, column_errors = sigrok(samples)
    assert row_errors == column_errors == 0
    assert [t for k, t in enumerate(got) if k == 0 or t != got[k - 1]] == tags, got
    assert got.count(tags[0]) == 3 and len(got) >= 6, got
    # The first tag bit by bit: three frames, then the next tag.
    start = samples.index(0) - TAG_BIT / STEP / 2
    assert line_bits(samples, start, 192) == frame(tags[0]) * 3


async def reader(dut):
    spi = await reset(dut)
    await load(spi, 1, 'em4100_reader.cham', 0x80)
    await spi.write(host.xbar_in_addr(1), [host.input_selects([host.in_pin_ui(0)])])
    return spi


async def drain(spi, got):
    while True:
        level = ((await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2) & 3
        if level:
            got += await spi.read(host.engine_addr(1, host.RX_FIFO), level)


async def send(dut, spi, bits, speed=1.0):
    for b in bits:
        for v in ((1, 0) if b else (0, 1)):
            spi._pin(0, v)
            await ClockCycles(dut.clk, round(READ_BIT / 2 / speed))


@cocotb.test()
async def chip_em4100_read(dut):
    """Tags that enter the field in the middle of a frame, among them the
    numbers with the longest runs; a second frame follows at once. The reader
    needs a 0 followed by a 1 to find the bits. Tag 0 has only one, right
    before each frame."""
    rng = random.Random(125)
    spi = await reader(dut)
    got = []
    cocotb.start_soon(drain(spi, got))
    want = []
    for tag, speed, cut, frames in ((rng.randrange(1 << 40), 1.0, 40, 2),
                                    (0, 1.05, 60, 1), (0xFFFFFFFFFF, 0.95, 55, 1)):
        await send(dut, spi, frame(tag)[cut:] + frame(tag) * frames, speed)
        await ClockCycles(dut.clk, 5 * READ_BIT + rng.randrange(READ_BIT))
        want += [tag >> 32, tag & 0xFFFFFFFF] * frames
    await ClockCycles(dut.clk, 3000)
    assert got == want, ([hex(w) for w in got], [hex(w) for w in want])


@cocotb.test(skip=oracle is None)
async def chip_em4100_negative(dut):
    """Reader: a flipped data bit, column parity bit and stop bit are flagged,
    and a frame with a missing edge gives nothing. Tag's waveform: sigrok
    reports the parity errors of a flipped bit and gives no tag."""
    spi = await reader(dut)
    got = []
    reading = cocotb.start_soon(drain(spi, got))
    tag = 0x5A1234C0DE
    good = frame(tag)

    def flip(k):
        return good[:k] + [1 - good[k]] + good[k + 1:]
    # Bit 9 + 5 * 4 + 1: row 4, the second data bit. Bits 59 to 62: columns.
    for bits in (good[50:] + flip(30), flip(61), flip(63)):
        await send(dut, spi, bits)
    await send(dut, spi, good[:20])
    await ClockCycles(dut.clk, READ_BIT)                 # one bit without an edge
    await send(dut, spi, good[21:] + good)
    await ClockCycles(dut.clk, 3000)
    reading.cancel()
    spi._pin(7, 1)
    spi._pin(6, 0)
    await ClockCycles(dut.clk, 12)
    data = tag & 0xFFFFFFFF
    row4 = 1 << 2 + 4 * 5                                # weight of that data bit
    assert got == [0x5A | (0x80 | 1 << 3) << 8, data ^ row4, 0x5A | 1 << 2 << 8, data,
                   0x5A | 1 << 8, data, 0x5A, data], [hex(w) for w in got]

    await load(spi, 0, 'em4100_tag.cham', 0)
    await ClockCycles(dut.clk, 100)
    samples = []
    recorder = cocotb.start_soon(record(dut, samples))
    await spi.write(host.engine_addr(0, host.TX_FIFO), [tag >> 32, data])
    await ClockCycles(dut.clk, round(1.3 * 64 * TAG_BIT))
    recorder.cancel()
    assert sigrok(samples) == ([tag], 0, 0)
    start = samples.index(0) - TAG_BIT / STEP / 2
    a, b = (round(start + k * TAG_BIT / STEP) for k in (30, 31))
    assert sigrok(samples[:a] + [1 - v for v in samples[a:b]] + samples[b:]) == ([], 1, 1)
