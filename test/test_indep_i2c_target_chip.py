# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/i2c_target, written from the I2C-bus
specification (UM10204) and the README without seeing the firmware or its
first tests. docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, CLOCK_PS, Pads, cases, host, load, pop, program, push, reset, seeded,
                   spawn, start)

E = 1
H = 80 * CLOCK_PS                 # half a bit: the README's fastest


class Controller:
    """An I2C controller that waits for a stretched clock."""

    def __init__(self, pads, half=H):
        self.pads, self.h = pads, half

    async def wait(self, part=1.0):
        await Timer(round(self.h * part), 'ps')

    def sda(self, v):
        self.pads.set('sda', 'ctl', v)

    async def scl(self, v):
        self.pads.set('scl', 'ctl', v)
        n = 0
        while v and not self.pads.level['scl']:
            await Timer(100_000, 'ps')
            n += 1
            assert n < 20_000, 'SCL held low for 2 ms'

    async def start(self):
        """START, also a repeated one: SCL is low or the bus is idle."""
        self.sda(1)
        await self.wait(0.5)
        await self.scl(1)
        await self.wait()
        self.sda(0)
        await self.wait()
        await self.scl(0)
        await self.wait(0.5)

    async def stop(self):
        self.sda(0)
        await self.wait(0.5)
        await self.scl(1)
        await self.wait()
        self.sda(1)
        await self.wait(2)

    async def bit(self, v):
        self.sda(v)
        await self.wait(0.5)
        await self.scl(1)
        await self.wait(0.5)
        got = self.pads.level['sda']
        await self.wait(0.5)
        await self.scl(0)
        await self.wait(0.5)
        return got

    async def write(self, byte):
        """True when the byte was acknowledged."""
        for k in range(8):
            v = byte >> (7 - k) & 1
            assert await self.bit(v) == v, 'SDA held low under our 1'
        return await self.bit(1) == 0

    async def read(self, ack):
        v = 0
        for _ in range(8):
            v = v << 1 | await self.bit(1)
        await self.bit(0 if ack else 1)
        return v


class Host:
    """Empties the RX FIFO, queues reply bytes when a read is announced."""

    def __init__(self, spi, rng):
        self.spi, self.rng = spi, rng
        self.words, self.replies = [], []
        self.lazy = 0                    # up to this many us between looks

    async def run(self):
        while True:
            if self.lazy:
                await Timer(self.rng.randrange(1, self.lazy * 1000), 'ns')
            for w in await pop(self.spi, E):
                self.words.append(w)
                if w == host.I2C_TARGET_READ:
                    todo, self.replies = self.replies, []
                    for b in todo:
                        await push(self.spi, E, b)


async def setup(dut, rng):
    spi = await reset(dut)
    pads = Pads(dut, {'scl': [0], 'sda': [1]})
    await spi.write(host.xbar_in_addr(E), [host.input_selects(
        [host.in_pin_uio(0), host.in_pin_uio(1)])])
    await load(spi, E, program('i2c_target/i2c_target.cham'), 0x100, out_right=False,
               in_right=False, out_base=1, in_base=1, pull_bits=8)
    await start(spi, E)
    spawn(pads.run())
    wrong = []

    def saw(net, level):
        # Only the controller may move SDA while SCL is high.
        if net == 'sda' and pads.level['scl'] and pads.driven['sda'][-1][0] == \
                pads.history['sda'][-1][0]:
            wrong.append(pads.history['sda'][-1])
    pads.watch.append(saw)
    h = Host(spi, rng)
    spawn(h.run())
    await Timer(5_000_000, 'ps')
    return Controller(pads), h, pads, wrong


async def drain(h, count, us=400):
    for _ in range(us):
        if len(h.words) >= count:
            break
        await Timer(1_000_000, 'ps')
    await Timer(60_000_000, 'ps')


@cocotb.test(skip=GATES)
async def chip_indep_i2c_target_mix(dut):
    """Random writes, reads, combined transfers, other addresses, empty and
    aborted transfers, with a host that is quick or slow."""
    rng = seeded(dut, 'i2c_target_mix')
    c, h, pads, wrong = await setup(dut, rng)
    kinds = ['write', 'read', 'combined', 'other', 'empty', 'restart']
    n = cases(12)
    for k in range(n):
        kind = kinds[k % len(kinds)]
        h.words.clear()
        h.lazy = rng.choice([0, 0, 300])
        c.h = H * rng.choice([1, 1, 2])
        data = rng.randbytes(rng.randrange(1, 6))
        back = rng.choice([rng.randbytes(rng.randrange(1, 5)), b'\x00\xff', b'\xff\x00\x00'])
        note = '%d %s %s %s' % (k, kind, data.hex(), back.hex())
        want = []
        if kind in ('write', 'combined', 'restart'):
            await c.start()
            assert await c.write(0xA0), note
            if kind == 'restart':
                # A repeated START straight after the address, no data.
                await c.start()
                assert await c.write(0xA0), note
            for i, b in enumerate(data):
                assert await c.write(b), note
                want.append(b | (0x100 if i == 0 else 0))
        if kind in ('read', 'combined'):
            h.replies = list(back)
            await c.start()
            assert await c.write(0xA1), note
            want.append(0x200)
            got = bytes([await c.read(i < len(back) - 1) for i in range(len(back))])
            assert got == back, '%s: read %s' % (note, got.hex())
        if kind == 'other':
            await c.start()
            a = rng.choice([0, 0xA2, 0x20, 0xE0, 0xF0, 0xFE, rng.randrange(256)])
            a = 0xA2 if a & 0xFE == 0xA0 else a
            assert not await c.write(a), '%s: address byte %#x acknowledged' % (note, a)
            for b in (0xA0, 0xA1):              # data for someone else
                assert not await c.write(b), note
            if rng.random() < 0.5:              # then a repeated START to us
                await c.start()
                assert await c.write(0xA0), note
                assert await c.write(0x5A), note
                want.append(0x15A)
        elif kind == 'empty':
            await c.start()
            assert await c.write(0xA0), note
        await c.stop()
        await drain(h, len(want))
        assert h.words == want, '%s: host got %s, expected %s' % (
            note, [hex(w) for w in h.words], [hex(w) for w in want])
        assert pads.level == {'scl': 1, 'sda': 1}, note
        assert not wrong, '%s: the target moved SDA while SCL was high' % note
    dut._log.info('%d transfers', n)


@cocotb.test(skip=GATES)
async def chip_indep_i2c_target_addresses(dut):
    """Only 0x50 answers, of all 128 addresses, for write and read."""
    rng = seeded(dut, 'i2c_target_addresses')
    c, h, pads, _ = await setup(dut, rng)
    todo = [a for a in range(256) if a & 0xFE != 0xA0]
    near = [0xA0 ^ 1 << k for k in range(1, 8)] + [0x00, 0xF0]
    for a in near if cases(100) < 246 else todo:
        await c.start()
        assert not await c.write(a), hex(a)
        await c.stop()
    await c.start()
    assert await c.write(0xA0)
    await c.stop()
    assert not h.words, h.words


@cocotb.test(skip=GATES)
async def chip_indep_i2c_target_void(dut):
    """START and then STOP at once. UM10204 calls this void message an
    illegal format. It may cost the next transfer, not more."""
    rng = seeded(dut, 'i2c_target_void')
    c, h, pads, _ = await setup(dut, rng)
    lost = 0
    for k in range(cases(6)):
        await c.start()
        await c.stop()
        for turn in range(2):
            h.words.clear()
            data = rng.randrange(256)
            await c.start()
            ok = [await c.write(0xA0), await c.write(data)]
            await c.stop()
            await drain(h, 1, us=100)
            if ok == [True, True] and h.words == [0x100 | data]:
                continue
            assert turn == 0, 'still lost after two transfers: %s %s' % (ok, h.words)
            assert ok == [False, False] and not h.words, (ok, h.words)
            lost += 1
    dut._log.info('%d void messages, %d next transfers lost', cases(6), lost)
