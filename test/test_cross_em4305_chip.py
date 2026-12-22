"""Cross test of programs/em4305 (sealed list #6) by a session that has not
read the programs or their first test. Source: EM Microelectronic data sheet
4205-4305-DS-01 version 6.0, opened as text (forward link, pages 8 to 11),
and the program's README for the host words."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

PERIOD = 8                    # us, 125 kHz
SCALE = 60
LOGIN, WRITE, READ, DISABLE, PROTECT = (0, 0, 1), (0, 1, 0), (1, 0, 0), (1, 0, 1), (1, 1, 0)


def command(code, addr=None, data=None):
    """Tables 11 and 12: the bits after the first field stop."""
    bits = [0] + list(code) + [sum(code) % 2]
    if addr is not None:
        a = [addr >> k & 1 for k in range(4)]
        bits += a + [0, 0, sum(a) % 2]
    if data is not None:
        d = [data >> k & 1 for k in range(32)]
        for r in range(4):
            row = d[8 * r:8 * r + 8]
            bits += row + [sum(row) % 2]
        bits += [sum(d[c::8]) % 2 for c in range(8)] + [0]
    return bits


def header(code, addr=None, data=None):
    h = sum(b << k for k, b in enumerate(code))
    if addr is not None:
        h |= 8 | addr << 4
    return [h | (data is not None) << 10] + ([] if data is None else [data])


def field_on(bits):
    """Periods of field between the field stops: 32 for a 1, 18 before the
    stop of a 0 (page 9)."""
    runs, ones = [], 0
    for b in bits:
        if b:
            ones += 1
        else:
            runs.append(32 * ones + 18)
            ones = 0
    return runs


def check_envelope(b, frames, on_min=16):
    """Page 8: a stop for a 0 must come while the modulator is on, periods 16
    to 32 of the bit. Page 9 proposes 18 periods of field, then a stop of at
    least 14 and at most 23."""
    stops = [(lv, w / PERIOD) for lv, w in b.pulses(out(0))]
    if stops and stops[0][0] == 0:       # before the program drives the field
        stops = stops[1:]
    stops = stops[1:]                    # field on before the first command
    k = 0
    for bits in frames:
        assert stops[k][0] == 0 and abs(stops[k][1] - 55) < 1, (k, stops[k])
        for r in field_on(bits):
            on, off = stops[k + 1][1], stops[k + 2][1]
            assert r - 18 + on_min - 0.1 < on < r + 1 and 14 <= off < 24, (bits, r, on, off)
            k += 2
        k += 2
    assert k >= len(stops), 'more field stops than commands'


@cocotb.test()
async def cross_em4305_reader(dut):
    """Every command and the ends of address and data, queued together."""
    r = rng('em4305 reader')
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'em4305/em4305_reader.cham', PERIOD, outs=[out(0)])
    await b.start(0)
    await b.wait(1000)
    todo = [(WRITE, 0, 0), (WRITE, 15, 0xFFFFFFFF), (READ, 8, None), (READ, 1, None),
            (DISABLE, None, 0xFFFFFFFF), (LOGIN, None, 0x80000001),
            (PROTECT, 7, r.randrange(1 << 32)), (WRITE, r.randrange(16), r.randrange(1 << 32))]
    for c in todo:
        await b.put(0, header(*c))
    await b.wait(75 * 41 * PERIOD * 2)
    check_envelope(b, [command(*c) for c in todo])


@cocotb.test(expect_fail=True)
async def cross_em4305_field_on_18(dut):
    """Open finding. Page 9: "the reader field ON for 18 RF periods" before
    the stop of a 0, two periods into the time the modulator is on. The
    program stops the field after 16, right where that time begins."""
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'em4305/em4305_reader.cham', PERIOD, outs=[out(0)])
    await b.start(0)
    await b.wait(1000)
    await b.put(0, header(READ, 1))
    await b.wait(20 * 41 * PERIOD)
    check_envelope(b, [command(READ, 1)], on_min=18)


@cocotb.test()
async def cross_em4305_late_data(dut):
    """The data word reaches the FIFO 6 ms after the header. A field that
    stays on meanwhile would read as a row of 1s."""
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'em4305/em4305_reader.cham', PERIOD, outs=[out(0)])
    await b.start(0)
    await b.wait(1000)
    words = header(WRITE, 5, 0x12345678)
    await b.put(0, words[:1])
    await b.wait(6000)
    await b.put(0, words[1:])
    await b.wait(75 * 41 * PERIOD)
    check_envelope(b, [command(WRITE, 5, 0x12345678)])


def tag_words(bits):
    """README: first bit in the highest place, 32 bits and the rest."""
    def num(x):
        return int(''.join(map(str, x)) or '0', 2)
    return [num(bits[:32]), num(bits[32:])]


async def send(b, bits, first=55, off=23, on=18, one=32):
    b.drive(ui(0), 0)
    await b.wait(first * PERIOD)
    b.drive(ui(0), 1)
    for bit in bits:
        await b.wait((one if bit else on) * PERIOD)
        if not bit:
            b.drive(ui(0), 0)
            await b.wait(off * PERIOD)
            b.drive(ui(0), 1)


async def tag(dut):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(ui(0), 1)
    await b.load(1, 'em4305/em4305_tag.cham', PERIOD, ins=[ui(0)], in_right=False)
    await b.start(1)
    await b.wait(1000)
    return b


@cocotb.test()
async def cross_em4305_tag_stops(dut):
    """Page 9: a 0 is 18 periods on, then a stop of 14 periods, up to 23."""
    r = rng('em4305 tag')
    b = await tag(dut)
    for off in (14, 18, 23):
        for c in ((READ, r.randrange(16)), (WRITE, r.randrange(16), r.randrange(1 << 32))):
            bits = command(*c)
            await send(b, bits, off=off)
            await b.wait(400 * PERIOD)
            assert await b.get(1, 2, 20_000) == tag_words(bits), (off, c)


@cocotb.test()
async def cross_em4305_tag_recovers(dut):
    """Page 8: a first field stop without a 0 returns the tag to its default
    read. The next command must arrive. So must one after a command that
    breaks off, and one after a code that is not supported."""
    b = await tag(dut)
    good = command(LOGIN, None, 0xC0DE1234)
    for bad in ([1, 1], command(WRITE, 3, 7)[:20], command((0, 1, 1))):
        await send(b, bad)
        await b.wait(1000 * PERIOD)
        if await b.rx_level(1):
            await b.get(1, await b.rx_level(1))
        await send(b, good)
        await b.wait(400 * PERIOD)
        assert await b.get(1, 2, 20_000) == tag_words(good), bad
