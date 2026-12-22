# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/spi_target, written from the usual SPI mode
0 definition and the README without seeing the firmware or its first tests.
docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, CLOCK_PS, Pads, cases, host, levels, load, pop, program, push, reset,
                   seeded, spawn, start)

E = 1
SCK, MOSI, MISO, CS = 0, 1, 2, 3


async def setup(dut):
    spi = await reset(dut)
    pads = Pads(dut, {'sck': [SCK], 'mosi': [MOSI], 'miso': [MISO], 'cs': [CS]})
    pads.set('sck', 'ctl', 0)
    pin = host.in_pin_uio
    await spi.write(host.xbar_in_addr(E), [host.input_selects(
        [pin(SCK), pin(MOSI), None, pin(CS)])])
    await load(spi, E, program('spi_target/spi_target.cham'), 0x100, out_base=2, in_base=1,
               out_right=False, in_right=False, pull_bits=8, autopush=True, push_bits=8)
    await start(spi, E)
    spawn(pads.run())
    await Timer(3_000_000, 'ps')
    return spi, pads


async def clocks(n):
    await Timer(round(n * CLOCK_PS), 'ps')


async def shift(pads, bits, half):
    """Clock bits out, sample MISO on the rising edge."""
    got = []
    for b in bits:
        pads.set('mosi', 'ctl', b)
        await clocks(half)
        got.append(pads.level['miso'])
        pads.set('sck', 'ctl', 1)
        await clocks(half)
        pads.set('sck', 'ctl', 0)
    return got


def msb(v):
    return [v >> (7 - k) & 1 for k in range(8)]


def value(bits):
    return int(''.join(map(str, bits)), 2)


@cocotb.test(skip=GATES)
async def chip_indep_spi_target(dut):
    """Random selections of 0 to 4 bytes, some cut in the middle of a byte.
    The replies follow the README's rules, tracked by a queue model."""
    rng = seeded(dut, 'spi_target')
    spi, pads = await setup(dut)
    queue, held = [], None            # replies in the chip; one loaded but unsent
    n = cases(30)
    for k in range(n):
        half = rng.choice([64, 64, 90, 200])
        size, cut = rng.randrange(0, 5), rng.choice([0, 0, rng.randrange(1, 8)])
        while len(queue) < 2 and rng.random() < 0.6:
            queue.append(rng.randrange(256))
            await push(spi, E, queue[-1])
        before = 'queue %s, held %s' % (queue, held)
        pads.set('cs', 'ctl', 0)
        await clocks(80 + rng.randrange(60))
        reply = held if held is not None else queue.pop(0) if queue else None
        held = None
        want, sent, seen, got = [], [], [], []
        for i in range(size):
            b = rng.randrange(256)
            sent.append(b)
            want.append(0xFF if reply is None else reply)
            got.append(value(await shift(pads, msb(b), half)))
            reply = queue.pop(0) if queue else None
            if i % 2:
                seen += await pop(spi, E)
        part = await shift(pads, msb(rng.randrange(256))[:cut], half)
        full = msb(0xFF if reply is None else reply)
        await clocks(half)
        pads.set('cs', 'ctl', 1)
        await clocks(90)
        if not cut:
            held = reply
        assert pads.chip(MISO) is None, 'MISO still driven'
        while (await levels(spi, E))[1]:
            seen += await pop(spi, E)
        note = '%d: %d bytes and %d bits, half %d, %s' % (k, size, cut, half, before)
        assert seen == sent, '%s: received %s, sent %s' % (note, seen, sent)
        assert got == want and part == full[:cut], '%s: replies %s %s, expected %s %s' % (
            note, got, part, want, full[:cut])
    dut._log.info('%d selections', n)


@cocotb.test(skip=GATES)
async def chip_indep_spi_target_deaf(dut):
    """Clocks while not selected are for someone else."""
    rng = seeded(dut, 'spi_target_deaf')
    spi, pads = await setup(dut)
    for _ in range(cases(4)):
        await shift(pads, [rng.randrange(2) for _ in range(rng.randrange(1, 20))], 64)
        assert pads.chip(MISO) is None and not await pop(spi, E)
        b = rng.randrange(256)
        pads.set('cs', 'ctl', 0)
        await clocks(90)
        assert value(await shift(pads, msb(b), 64)) == 0xFF
        await clocks(64)
        pads.set('cs', 'ctl', 1)
        await clocks(90)
        assert await pop(spi, E) == [b]
