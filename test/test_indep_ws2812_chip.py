# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/ws2812, written from the WS2812B datasheet
and the README without seeing the programs or their first tests."""

import cocotb
from cocotb.triggers import Timer, ValueChange

from indep import (GATES, cases, host, load, now_ps, program, push, reset, seeded,
                   spawn, start)

E = 1
PIN = 2                           # uo_out bit
US = 1_000_000


class Led:
    """Decodes the line by pulse width: frames of bits between gaps of 50 us
    or more, the oldest figure for the reset time. WS2812B: T0H 0.4 us, T1H
    0.8 us, each +-150 ns, T0L 0.85 us and T1L 0.45 us."""

    def __init__(self, dut):
        self.dut = dut
        self.frames = [[]]
        self.faults = []
        self.gaps = []
        self.rise, self.fall = None, now_ps()
        self.widths = {0: set(), 1: set()}
        self.periods = []
        spawn(self.run())

    def level(self):
        return int(self.dut.uo_out.value) >> PIN & 1

    async def run(self):
        last = self.level()
        while True:
            await ValueChange(self.dut.uo_out)
            v = self.level()
            if v == last:
                continue
            last, t = v, now_ps()
            if v:
                low = t - self.fall
                if low >= 50 * US:
                    self.gaps.append(low)
                    if self.frames[-1]:
                        self.frames.append([])
                elif self.rise is not None:
                    self.periods.append(t - self.rise)
                    if low < 0.3 * US:
                        self.faults.append('low for %d ns' % (low // 1000))
                    elif low > 5 * US:              # some parts latch from here on
                        self.faults.append('low for %d ns inside a frame' % (low // 1000))
                self.rise = t
            elif self.rise is not None:
                self.fall = t
                high = t - self.rise
                bit = int(high > 0.6 * US)
                self.widths[bit].add(high // 1000)
                want = 0.8 * US if bit else 0.4 * US
                if abs(high - want) > 0.15 * US:
                    self.faults.append('high for %d ns' % (high // 1000))
                self.frames[-1].append(bit)

    def data(self, k):
        b = self.frames[k]
        assert len(b) % 8 == 0, '%d bits' % len(b)
        return bytes(int(''.join(map(str, b[i:i + 8])), 2) for i in range(0, len(b), 8))


async def setup(dut, prog, **cfg):
    spi = await reset(dut)
    await spi.write(host.xbar_out_addr(PIN), [host.route(host.src_engine(E, 0))])
    await load(spi, E, prog, 0x1E0, out_right=False, **cfg)
    return spi


@cocotb.test(skip=GATES)
async def chip_indep_ws2812_framebuffer(dut):
    """Random tables, rewritten while the frames run: every frame is the old
    table or the new one word by word, and the next one is the new one."""
    rng = seeded(dut, 'ws2812_framebuffer')
    prog = program('ws2812/ws2812_framebuffer.cham')
    at = prog.labels['pixels']
    spi = await setup(dut, prog)
    table = [rng.getrandbits(32) for _ in range(3)]
    await spi.write(at, table)
    led = Led(dut)
    await start(spi, E)
    for k in range(cases(5)):
        n = len(led.frames)
        while len(led.frames) < n + 1 or len(led.frames[-1]) == 0:
            await Timer(20, 'us')
        # Frame n has started. Change the table somewhere inside it.
        await Timer(rng.randrange(1, 100), 'us')
        old, table = table, [rng.getrandbits(32) for _ in range(3)]
        await spi.write(at, table)
        while len(led.frames) < n + 3:
            await Timer(20, 'us')
        mixed, new = led.data(n), led.data(n + 1)
        words = [int.from_bytes(mixed[i:i + 4], 'big') for i in range(0, 12, 4)]
        assert len(mixed) == 12 and all(w in p for w, p in zip(words, zip(old, table))), (
            mixed.hex(), [hex(w) for w in old + table])
        assert new == b''.join(w.to_bytes(4, 'big') for w in table), new.hex()
    assert not led.faults, led.faults[:5]
    assert min(led.gaps[1:]) >= 280 * US, led.gaps
    dut._log.info('high times ns %s, longest period %d ns, gaps from %d us', led.widths,
                  max(led.periods) // 1000, min(led.gaps[1:]) // US)


@cocotb.test(skip=GATES)
async def chip_indep_ws2812(dut):
    """Random GRB bytes from the TX FIFO, bit 31 first, with random pauses
    long enough to end a frame."""
    rng = seeded(dut, 'ws2812')
    spi = await setup(dut, program('ws2812/ws2812.cham'), autopull=True)
    await start(spi, E)
    await Timer(60, 'us')
    led = Led(dut)
    want = []
    for _ in range(cases(8)):
        words = [rng.choice([0, 0xFFFFFFFF, rng.getrandbits(32)])
                 for _ in range(3 * rng.randrange(1, 4))]
        for w in words:
            await push(spi, E, w)
        want.append(b''.join(w.to_bytes(4, 'big') for w in words))
        await Timer(140 + rng.randrange(300), 'us')
    got = [led.data(k) for k in range(len(led.frames)) if led.frames[k]]
    assert got == want, ([g.hex() for g in got], [w.hex() for w in want])
    assert not led.faults, led.faults[:5]
