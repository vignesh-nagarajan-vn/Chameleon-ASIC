# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/can/can_tx.cham, written from ISO 11898-1 and
the README without seeing the program or its first tests."""

import cocotb
from cocotb.triggers import Timer, ValueChange

from indep import (GATES, CLOCK_PS, SHORT, cases, host, levels, load, now_ps, program, push, reset,
                   seeded, spawn, start)
from indep_can import Frame, encode

E = 0


async def setup(dut, clocks):
    """The program on lane 0 and uo_out[0]. Returns (spi, bit in ps, the
    level changes of the line)."""
    spi = await reset(dut)
    ldiv = round(clocks * 256)
    for r, v in [(host.L_DIV, ldiv), (host.L_CTRL, host.lane_ctrl(15, False, 5, 2))] + \
            host.lane_crc_preset('a', 15, 0x4599, 0, 0, 0):
        await spi.write(host.lane_addr(0, r), [v])
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0))])
    await load(spi, E, program('can/can_tx.cham'), 0x100, autopull=True)
    await start(spi, E)
    await Timer(3_000_000, 'ps')
    log = [(now_ps(), int(dut.uo_out.value) & 1)]
    assert log[0][1] == 1, 'the idle line is dominant'

    async def watch():
        while True:
            await ValueChange(dut.uo_out)
            if int(dut.uo_out.value) & 1 != log[-1][1]:
                log.append((now_ps(), int(dut.uo_out.value) & 1))
    spawn(watch())
    return spi, ldiv / 256 * CLOCK_PS, log


async def send(spi, ident, data):
    """Two words in one SPI frame: the program does not wait for data in the
    middle of a frame, the line would go idle."""
    words = host.can_words(ident, data)
    while (await levels(spi, E))[0]:
        pass
    await spi.write(host.engine_addr(E, host.TX_FIFO), words[:2])
    for w in words[2:]:
        await push(spi, E, w)


def random_frame(rng):
    n = rng.randrange(1, 9)
    fill = rng.choice([None, None, 0, 0xFF])
    return Frame(rng.choice([0, 0x7FF, rng.getrandbits(11), rng.getrandbits(11)]), 0, 0, n,
                 bytes(rng.randrange(256) if fill is None else fill for _ in range(n)))


def split(log, want, bit):
    """Check the line against the frames bit by bit, up to the end of EOF.
    Returns the recessive bits between each EOF and the next frame."""
    at, end, gaps = 0, None, []
    for f in want:
        while at < len(log) and log[at][1]:
            at += 1
        assert at < len(log), 'a frame is missing'
        t = log[at][0]
        if end is not None:
            gaps.append((t - end) / bit)
        # Nobody acknowledges here, so the ACK slot stays recessive.
        line = [b for b, _ in encode(f)]
        got, k = [], at
        for i in range(len(line)):
            while k + 1 < len(log) and log[k + 1][0] <= t + (i + 0.5) * bit:
                k += 1
            got.append(log[k][1])
        assert got == line, '%s\n%s\n%s' % (f, ''.join(map(str, got)), ''.join(map(str, line)))
        for a, _ in log[at:k + 1]:
            off = (a - t + bit / 2) % bit - bit / 2
            assert abs(off) < 1.5 * CLOCK_PS, 'an edge %d ps from its place' % off
        at, end = k + 1, t + len(line) * bit
    assert at >= len(log), 'more on the line than was sent'
    return gaps


@cocotb.test(skip=GATES)
async def chip_indep_can_tx_only(dut):
    """Random standard data frames of 1 to 8 bytes, every bit and edge."""
    rng = seeded(dut, 'can_tx_only')
    for clocks in [60] if SHORT else [60, 97.3, 120, 480]:
        spi, bit, log = await setup(dut, clocks)
        want = [random_frame(rng) for _ in range(cases(25))]
        for f in want:
            await send(spi, f.ident, f.data)
            if rng.random() < 0.5:
                await Timer(round(rng.uniform(0, 200) * bit), 'ps')
        await Timer(round(300 * bit), 'ps')
        gaps = split(log, want, bit)        # none if the scale leaves one frame
        dut._log.info('%g clocks a bit: %d frames, gaps from %.2f bits', clocks, len(want),
                      min(gaps, default=float('nan')))


@cocotb.test(skip=GATES)
async def chip_indep_can_tx_intermission(dut):
    """Two frames queued together have 3 recessive bits between them."""
    rng = seeded(dut, 'can_tx_intermission')
    spi, bit, log = await setup(dut, 60)
    want = [random_frame(rng) for _ in range(max(2, cases(12)))]
    for f in want:
        await send(spi, f.ident, f.data)
    await Timer(round(300 * bit), 'ps')
    gaps = split(log, want, bit)
    dut._log.info('gaps after EOF, bits: %s', ' '.join('%.2f' % g for g in gaps))
    assert min(gaps) > 2.8, 'a frame starts %.2f bits after EOF' % min(gaps)
