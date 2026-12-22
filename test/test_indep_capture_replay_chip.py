# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/capture_replay, written from its README
without seeing the programs or their first tests."""

import cocotb
from cocotb.triggers import ClockCycles, Timer, ValueChange

from indep import (GATES, CLOCK_PS, SHORT, cases, host, load, now_ps, program, reset, seeded,
                   spawn, start)

BUF = 0x200
ON = 63              # crossbar source: constant 1. replay does not enable its pins
IRQ_STATUS = host.global_addr(host.G_IRQ_STATUS)


async def irq(spi, engine, wait=200):
    """Wait for the engine's interrupt; returns its code."""
    for _ in range(wait):
        if (await spi.read(IRQ_STATUS))[0] >> engine & 1:
            return (await spi.read(host.engine_addr(engine, 0x17)))[0] >> 8 & 0xFF
    raise AssertionError('no interrupt')


@cocotb.test(skip=GATES)
async def chip_indep_capture(dut):
    """Random levels on 8 pins, changing at any clock. One grid of evenly
    spaced instants must explain every sample, and start at the trigger."""
    rng = seeded(dut, 'capture')
    for k in range(cases(6)):
        spi = await reset(dut)
        e, div = rng.choice([1, 2, 3]), rng.choice([0x100, 0x100, 0x200, 0x340])
        words = rng.choice([1, 2, 5, 12])
        step = 16 * div // 256
        prog = program('capture_replay/capture.cham')
        dut.uio_in.value = 0xFF
        spi._pin(0, 1)
        await spi.write(BUF, [0xDEADBEEF] * (words + 2))
        await load(spi, e, prog, div, in_right=False, out_right=False)
        await start(spi, e)
        await spi.write(host.engine_addr(e, host.TX_FIFO), [words - 1 << 16 | BUF])
        # Pins 1 to 7 may move before the trigger; pin 0 may not.
        await ClockCycles(dut.clk, 200)
        t0, log = now_ps(), []
        level, first = 0xFF, True
        for _ in range(words * 4 * step // 11 + 12):
            level = rng.getrandbits(8) if not first else level & 0xFE
            for p in range(5):
                spi._pin(p, level >> p & 1)
            dut.uio_in.value = 0xF8 | level >> 5
            log.append(((now_ps() - t0) // CLOCK_PS, level))
            # The trigger is looked at once a tick, so its first low lasts one.
            await ClockCycles(dut.clk, rng.randrange(step // 4 + 1 if first else 1, 22))
            first = False
        assert await irq(spi, e) == 1
        data = await spi.read(BUF, words + 2)
        assert data[words:] == [0xDEADBEEF] * 2, 'wrote past the buffer'
        got = [w >> s & 0xFF for w in data[:words] for s in (24, 16, 8, 0)]

        def at(t):
            return [v for c, v in log if c <= t][-1] if t >= 0 else 0xFF
        fits = [d for d in range(0, 8 * step)
                if all(at(d + i * step) == g for i, g in enumerate(got))]
        assert fits, (hex(div), [hex(g) for g in got], log)
        dut._log.info('DIV %#x, %d words: first sample %d to %d clocks after the trigger',
                      div, words, fits[0] - 3, fits[-1] - 3)
        # 3 clocks of synchronizer and register are in the offset.
        assert fits[0] - 3 <= step, 'the first sample comes late'


@cocotb.test(skip=GATES)
async def chip_indep_replay(dut):
    """Random samples come out in order at one spacing, exact to the clock."""
    rng = seeded(dut, 'replay')
    for k in range(cases(6)):
        spi = await reset(dut)
        div = rng.choice([0x100, 0x200, 0x700])
        words = rng.choice([1, 2, 7, 16])
        step = 16 * div // 256 * CLOCK_PS
        for p in (6, 7):
            await spi.write(host.xbar_bidir_addr(p), [host.route(host.src_engine(0, p), ON)])
        table = [rng.getrandbits(32) for _ in range(words)]
        await spi.write(BUF, table)
        await load(spi, 0, program('capture_replay/replay.cham'), div, out_right=False,
                   in_right=False)
        await start(spi, 0)
        hold = rng.getrandbits(8)

        def level():
            return int(dut.uo_out.value) & 0x3F | int(dut.uio_out.value) & 0xC0
        log = []

        async def watch(pins):
            while True:
                await ValueChange(pins)
                await Timer(1, 'ps')
                v = level()
                if not log or v != log[-1][1]:
                    log.append((now_ps(), v))
        spawn(watch(dut.uo_out))
        spawn(watch(dut.uio_out))
        await spi.write(host.engine_addr(0, host.TX_FIFO), [words - 1 << 16 | BUF])
        await ClockCycles(dut.clk, 300)
        await spi.write(host.engine_addr(0, host.TX_FIFO),
                        [hold << 24 | rng.getrandbits(24)])
        assert await irq(spi, 0) == 1
        await ClockCycles(dut.clk, 300)
        want = [w >> s & 0xFF for w in table for s in (24, 16, 8, 0)]
        # The changes seen, from the hold level on, against those of the table.
        n = next(i for i, (t, v) in enumerate(log) if v == hold) if log and hold else 0
        seen = log[n:]
        changes, last = [], hold
        for i, v in enumerate(want):
            if v != last:
                changes.append((i, v))
                last = v
        seen = [x for x in seen if x[1] != hold or x is not seen[0]] if seen else seen
        assert [v for _, v in seen] == [v for _, v in changes], (
            hex(hold), [hex(v) for _, v in log], [hex(v) for v in want])
        base = seen[0][0] - changes[0][0] * step
        for (t, _), (i, _) in zip(seen, changes):
            assert t - base == i * step, 'sample %d is %d clocks off' % (
                i, (t - base - i * step) // CLOCK_PS)
        assert level() == want[-1], 'the last sample does not stay'
        assert int(dut.uio_oe.value) & 0xC0 == 0xC0, 'pins 6 and 7 are not driven'


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_capture_then_replay(dut):
    """One engine stores a waveform on ui_in[4:0] and another plays it back
    from the same memory: the same samples at the same spacing."""
    rng = seeded(dut, 'capture_then_replay')
    for k in range(cases(3)):
        spi = await reset(dut)
        cap = program('capture_replay/capture.cham')
        rep = program('capture_replay/replay.cham', cap.base + len(cap.words))
        for p in range(5):
            spi._pin(p, 1)
        await load(spi, 2, cap, 0x100, in_right=False, out_right=False)
        await load(spi, 0, rep, 0x100, in_right=False, out_right=False)
        await start(spi, 2)
        words = 64
        go = [words - 1 << 16 | BUF]
        await spi.write(host.engine_addr(2, host.TX_FIFO), go)
        await ClockCycles(dut.clk, 100)
        spi._pin(0, 0)
        for _ in range(60):
            await ClockCycles(dut.clk, rng.randrange(17, 90))
            spi._pin(rng.randrange(5), rng.randrange(2))
        assert await irq(spi, 2) == 1
        want = [w >> s & 0x1F for w in await spi.read(BUF, words) for s in (24, 16, 8, 0)]
        got = []

        async def sample():
            async def until(same):
                while (int(dut.uo_out.value) & 0x1F == 0x1F) != same:
                    await ClockCycles(dut.clk, 1)
            await until(True)
            await until(False)
            await ClockCycles(dut.clk, 8)
            for _ in want:
                got.append(int(dut.uo_out.value) & 0x1F)
                await ClockCycles(dut.clk, 16)
        assert want[0] != 0x1F
        task = spawn(sample())
        await start(spi, 0)
        await spi.write(host.engine_addr(0, host.TX_FIFO), go + [0xFF << 24])
        await task
        assert got == want, (got, want)
