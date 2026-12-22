"""Cross test of programs/t55xx by a session that did not write it and did
not open the programs or their test (docs/prereg/cross-test-brief.md).

Source of the rules: Microchip ATA5577C data sheet DS70005357B, opened for
this test, fixed bit length protocol in normal downlink mode, in field clocks:
start gap 8 to 50 (typical 15), write gap 8 to 20 (typical 10), field on 16 to
32 (24) for a 0 and 48 to 64 (56) for a 1, and the command ends when there is
no gap for more than 64."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

FIELD = ui(0)
COIL = out(0)
FC = 8.0                      # us, 125 kHz


async def reader(dut):
    b = Bench(dut, await reset(dut), scale=60)
    await b.load(0, 't55xx/t55xx_reader.cham', FC / 2, outs=[COIL], out_right=False, autopull=True)
    await b.start(0)
    return b


async def tag(dut):
    b = Bench(dut, await reset(dut), scale=30)
    await b.load(1, 't55xx/t55xx_tag.cham', FC / 4, ins=[FIELD], in_right=False, autopush=True)
    await b.start(1)
    return b


def gaps(b):
    """[(field clocks on before, gap clocks)] of the coil signal. A gap is the
    time without an edge, counted from the end of the last whole cycle."""
    rises = [t for t, lv in b.edges(COIL) if lv][1:]
    result, n = [], 1
    for x, y in zip(rises, rises[1:]):
        if y - x > 1.5 * FC:
            result.append((n, (y - x) / FC - 1))
            n = 0
        n += 1
    return result


async def send(b, bits, start=15, gap=10, zero=24, one=56, after=80):
    async def on(clocks):
        for _ in range(clocks):
            b.drive(FIELD, 1)
            await b.wait(FC / 2)
            b.drive(FIELD, 0)
            await b.wait(FC / 2)
    await b.wait(start * FC)
    for v in bits:
        await on(one if v else zero)
        await b.wait(gap * FC)
    await on(after)


async def field(b, clocks):
    await send(b, [], start=0, after=clocks)


def words(bits):
    """What the README says the tag gives for these command bits."""
    result = []
    for k in range(0, len(bits), 32):
        part = bits[k:k + 32]
        result.append(int(''.join(map(str, part)), 2))
    return result + [len(bits)]


def random_bits(r, n):
    return [1, 0] + [r.randrange(2) for _ in range(n - 2)]


async def reader_gaps(dut):
    b = await reader(dut)
    bits = random_bits(rng('t55 reader'), 38)
    value = int(''.join(map(str, bits)), 2) << 26
    await b.wait(100 * FC)
    await b.put(0, [37 << 16 | 99, value >> 32, value & 0xFFFFFFFF])
    await b.put(0, [1 << 16 | 99, 0x80000000])          # a second command at once
    await b.wait(3600 * FC)
    seen = gaps(b)
    assert len(seen) == 39 + 3, len(seen)
    return bits, seen


@cocotb.test()
async def cross_t55_reader_field_on(dut):
    """Field-on times and the start gap are inside the data sheet's limits,
    and more than 64 clocks lie between two queued commands."""
    bits, seen = await reader_gaps(dut)
    assert 8 <= seen[0][1] <= 50 and 8 <= seen[39][1] <= 50
    for v, (on, _) in zip(bits + [None, 1, 0], seen[1:]):
        if v is None:
            assert on > 64, 'the next start gap comes before the end of the command'
        else:
            assert (48 <= on <= 64) if v else (16 <= on <= 32), (v, on)


@cocotb.test(expect_fail=True)
async def cross_t55_reader_write_gap(dut):
    """Finding: the write gap is 24 field clocks. The ATA5577C allows 8 to 20
    in every fixed bit length mode (the T5557 is said to allow 30)."""
    _, seen = await reader_gaps(dut)
    write = [g for k, (_, g) in enumerate(seen) if k not in (0, 39)]
    assert all(8 <= g <= 20.5 for g in write), write[:3]


@cocotb.test()
async def cross_t55_tag_typical(dut):
    """The data sheet's typical times, two commands with 65 clocks between
    them, 32 bits exactly, and the gaps at their limits."""
    b = await tag(dut)
    r = rng('t55 tag')
    await field(b, 120)
    for n, times in ((38, {}), (32, dict(start=50, gap=20)), (2, dict(start=8, gap=8)),
                     (33, dict(zero=16, one=48))):
        bits = random_bits(r, n)
        want = words(bits)
        if n == 32:
            want = want[:1] + [32]
        task = cocotb.start_soon(b.get(1, len(want), timeout=3e4))
        await send(b, bits, after=70, **times)
        await field(b, 12)
        got = await task
        assert got == want, (n, [hex(w) for w in got], [hex(w) for w in want])


async def limits(dut, **times):
    b = await tag(dut)
    await field(b, 120)
    bits = [1, 0, 0, 1, 1, 0]
    task = cocotb.start_soon(b.get(1, 2, timeout=3e4))
    await send(b, bits, after=100, **times)
    got = await task
    assert got == words(bits), [hex(w) for w in got]


@cocotb.test(expect_fail=True)
async def cross_t55_tag_longest_zero(dut):
    """Finding: 32 field clocks are still a 0 for the ATA5577C. The tag takes
    16 to 31, as its README says."""
    await limits(dut, zero=32)


@cocotb.test()
async def cross_t55_tag_longest_one(dut):
    """64 field clocks are still a 1: only more than 64 end the command."""
    await limits(dut, one=64)


@cocotb.test()
async def cross_t55_tag_after_errors(dut):
    """The command after a broken one arrives: an illegal field-on time, and a
    field that goes away for 400 clocks in the middle of a command."""
    b = await tag(dut)
    r = rng('t55 errors')
    await field(b, 120)
    for kind in ('illegal', 'field lost'):
        if kind == 'illegal':
            await send(b, [1, 0, 1], after=0)
            await send(b, [1, 1], start=0, one=40, after=100)
            got = await b.get(1, await b.rx_level(1))
            assert got and got[-1] & 0x100, [hex(w) for w in got]
        else:
            await send(b, [1, 0, 1, 1], after=30)
            await b.wait(400 * FC)
            await field(b, 300)
            while await b.rx_level(1):
                await b.get(1, 1)
        bits = random_bits(r, 9)
        task = cocotb.start_soon(b.get(1, 2, timeout=3e4))
        await send(b, bits, after=100)
        got = await task
        assert got == words(bits), (kind, [hex(w) for w in got])
