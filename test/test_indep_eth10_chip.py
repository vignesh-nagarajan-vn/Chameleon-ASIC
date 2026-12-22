# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/10base_t, written from IEEE 802.3 and the
README without seeing the firmware or its first tests. The partner is
indep_eth.py. docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, SCALE, cases, host, load, now_ps, pop, program, push, reset, seeded,
                   spawn, start)
from indep_eth import Line, bits, fcs

GAP = 9_600_000
TX, RX = 0, 1
BUF = 0x200                       # above both programs; two buffers of 200 words


async def setup(dut, tx=False):
    spi = await reset(dut)
    line = Line(dut, lambda v: spi._pin(0, v))
    rx = program('10base_t/eth10_rx.cham')
    for r, v in host.eth10_rx_lane_regs():
        await spi.write(host.lane_addr(1, r), [v])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])
    await spi.write(host.xbar_in_addr(RX), [host.input_selects([host.in_pin_ui(0)])])
    await load(spi, RX, rx, 0x100)
    if tx:
        prog = program('10base_t/eth10_tx.cham', rx.base + len(rx.words))
        for r, v in host.eth10_tx_lane_regs():
            await spi.write(host.lane_addr(0, r), [v])
        await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0))])
        await spi.write(host.xbar_out_addr(1), [host.route(host.src_lane(0, n=True))])
        await load(spi, TX, prog, 0x100)
        assert prog.base + len(prog.words) <= BUF
        await start(spi, TX)
        spawn(line.run())
    await start(spi, RX)
    await Timer(2_000_000, 'ps')
    return spi, line, rx, prog if tx else None


async def take(spi, base):
    """Read the frame reported for the buffer at `base`."""
    words = await pop(spi, RX)
    out = []
    for w in words:
        n, ok, too_long = host.eth10_rx_frame(w, base)
        data = b''.join(x.to_bytes(4, 'little') for x in
                        (await spi.read(base, (n + 3) // 4) if n else []))[:n]
        out.append((data, ok, too_long))
    return out


@cocotb.test(skip=GATES)
async def chip_indep_eth10_rx(dut):
    """Every frame length modulo 4, random data, short and long preambles
    and random phase: the buffer holds the frame and the FCS."""
    rng = seeded(dut, 'eth10_rx')
    spi, line, rx, _ = await setup(dut)
    n = cases(20)
    for k in range(n):
        size = rng.choice([60, 61, 62, 63, rng.randrange(60, 200),
                           rng.randrange(700, 780) if SCALE > 1 else 60])
        f = rng.choice([rng.randbytes(size), bytes(size), b'\xff' * size, b'\x55' * size])
        await push(spi, RX, host.eth10_rx_buffer(BUF, 200))
        await Timer(rng.randrange(1, 100_000), 'ps')
        await line.send(f, preamble=rng.choice([7, 7, 6, 5, 9]))
        await Timer(2_000_000, 'ps')
        got = await take(spi, BUF)
        assert got == [(f + fcs(f), True, False)], (k, size, f.hex(), got)
    dut._log.info('%d frames', n)


@cocotb.test(skip=GATES)
async def chip_indep_eth10_rx_bad(dut):
    """Damaged frames are never reported as good, and the next good frame
    arrives."""
    rng = seeded(dut, 'eth10_rx_bad')
    spi, line, rx, _ = await setup(dut)
    kinds = ['flip', 'cut', 'flips', 'fcs', 'pulse', 'no SFD']
    n = cases(18)
    await push(spi, RX, host.eth10_rx_buffer(BUF, 200))
    for k in range(n):
        kind = kinds[k % len(kinds)]
        f = rng.randbytes(rng.randrange(60, 90))
        b = bits(b'\x55' * 7 + b'\xd5' + f + fcs(f))
        if kind in ('flip', 'flips'):
            for at in rng.sample(range(64, len(b)), 1 if kind == 'flip' else 5):
                b[at] ^= 1
        elif kind == 'cut':
            b = b[:rng.randrange(1, len(b))]
        elif kind == 'no SFD':
            b = [1, 0] * rng.randrange(20, 300)
        if kind == 'pulse':
            line.put(1)
            await Timer(100_000, 'ps')
            line.put(0)
        elif kind == 'fcs':
            await line.send(f, good=False)
        else:
            await line.send_bits(b, idle=rng.random() < 0.8)
        await Timer(GAP, 'ps')
        await Timer(30_000_000, 'ps')
        got = await take(spi, BUF)
        assert len(got) <= 1 and not [g for g in got if g[1]], (kind, len(b), got)
        if got:
            await push(spi, RX, host.eth10_rx_buffer(BUF, 200))
        g = rng.randbytes(rng.randrange(60, 80))
        await line.send(g)
        await Timer(2_000_000, 'ps')
        got = await take(spi, BUF)
        assert got == [(g + fcs(g), True, False)], ('after', kind, len(b), got)
        await push(spi, RX, host.eth10_rx_buffer(BUF, 200))
    dut._log.info('%d damaged frames', n)


@cocotb.test(skip=GATES)
async def chip_indep_eth10_rx_overflow(dut):
    """A frame longer than its buffer is marked and the memory after the
    buffer keeps its contents, at every length around the edge."""
    rng = seeded(dut, 'eth10_rx_overflow')
    spi, line, rx, _ = await setup(dut)
    for size in (79, 80, 81, 84) if SCALE < 1 else range(80 - 9, 80 + 20):
        words = 20                                    # 80 octets with the FCS
        guard = [rng.getrandbits(32) for _ in range(6)]
        await spi.write(BUF + words, guard)
        await push(spi, RX, host.eth10_rx_buffer(BUF, words))
        f = rng.randbytes(size - 4)
        await line.send(f)
        await Timer(2_000_000, 'ps')
        got = await take(spi, BUF)
        if size < 80:
            assert got == [(f + fcs(f), True, False)], (size, got)
        elif size == 80:                              # complete, but called too long
            assert got == [(f + fcs(f), False, True)], (size, got)
        else:
            assert len(got) == 1 and got[0][1:] == (False, True), (size, got)
        assert await spi.read(BUF + words, 6) == guard, 'wrote past the buffer, %d octets' % size


@cocotb.test(skip=GATES)
async def chip_indep_eth10_tx(dut):
    """The table in program memory replaced with random frames: what leaves
    is that frame with preamble, SFD, a right FCS and the gap, while frames
    also arrive."""
    rng = seeded(dut, 'eth10_tx')
    spi, line, rx, prog = await setup(dut, tx=True)
    at = prog.labels['table']                         # address of the preamble, SFD and 60 octets
    for k in range(cases(8)):
        f = rng.choice([rng.randbytes(60), bytes(60), b'\xff' * 60])
        table = b'\x55' * 7 + b'\xd5' + f
        await spi.write(at, [int.from_bytes(table[i:i + 4], 'little')
                                         for i in range(0, 68, 4)])
        n = len(line.frames)
        count = rng.randrange(1, 3)
        await push(spi, RX, host.eth10_rx_buffer(BUF, 200))
        for _ in range(count):
            await push(spi, TX, 1)
        g = rng.randbytes(rng.randrange(60, 120))
        await line.send(g)
        t = now_ps()
        while len(line.frames) < n + count and now_ps() - t < 400_000_000:
            await Timer(1_000_000, 'ps')
        await Timer(20_000_000, 'ps')
        assert not line.faults, line.faults
        assert [x for _, _, x in line.frames[n:]] == [f] * count, (k, f.hex(), line.frames[n:])
        assert await take(spi, BUF) == [(g + fcs(g), True, False)]
    dut._log.info('%d frames, %d with an extra pulse', len(line.frames), line.leads)


@cocotb.test(skip=GATES, expect_fail=True)     # FV-04
async def chip_indep_eth10_tx_lead(dut):
    """A frame starts with the first bit of its preamble, at any phase of
    the host's request."""
    rng = seeded(dut, 'eth10_tx_lead')
    spi, line, rx, prog = await setup(dut, tx=True)
    n = max(8, cases(16))
    for _ in range(n):
        await push(spi, TX, 1)
        await Timer(rng.randrange(1, 100_000_000), 'ps')
    await Timer(400_000_000, 'ps')
    assert len(line.frames) == n and not line.faults, line.faults
    dut._log.info('%d frames, %d with an extra pulse', n, line.leads)
    assert not line.leads, '%d of %d frames start with 100 ns high' % (line.leads, n)
