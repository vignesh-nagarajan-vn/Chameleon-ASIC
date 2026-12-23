"""Cross test of programs/sdq (sealed list #20) by a session that has not read
the programs or their first test. Source: general knowledge of the bq26100 and
bq2022A timing tables (reset at least 480 us, presence 15 to 60 us after it
and 60 to 240 us long, slot 60 to 120 us, strobe 1 to 15 us, a 0 held low for
at least 60 us) and the program's README. The data sheets were not opened."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, rng

BUS = bidir(0)
SCALE = 15


def crc8(data):
    crc = 0
    for d in data:
        for k in range(8):
            mix = (crc ^ d >> k) & 1
            crc = crc >> 1 ^ (0x8C if mix else 0)
    return crc


async def bench(dut, engine, name):
    b = Bench(dut, await reset(dut), scale=SCALE, od=[BUS])
    prog = await b.load(engine, 'sdq/' + name, 1.0, outs=[BUS], ins=[BUS])
    return b, prog


class Device:
    """A device by the data sheet, at chosen corners of its timing."""

    def __init__(self, b, ident, delay=15, width=60, hold=17):
        self.b, self.ident = b, ident
        self.delay, self.width, self.hold = delay, width, hold
        self.commands, self.lows, self.starts, self.alive = [], [], [], True
        cocotb.start_soon(self.run())

    async def low(self):
        b = self.b
        await b.until(BUS, 1)
        await b.until(BUS, 0)
        self.starts.append(b.us())

    async def run(self):
        b = self.b
        out, command, bits = [], 0, 0
        while True:
            await self.low()
            if not self.alive:
                continue
            if out and out.pop(0) == 0:
                b.drive(BUS, 0)
                await b.wait(self.hold)
                b.drive(BUS, None)
            t = self.starts[-1]
            await b.until(BUS, 1)
            width = b.us() - t
            self.lows.append(width)
            if width > 400:
                assert width >= 480, 'reset too short'
                await b.wait(self.delay)
                b.drive(BUS, 0)
                await b.wait(self.width)
                b.drive(BUS, None)
                out, command, bits = [], 0, 0
                self.up = b.us()
            elif bits < 8:
                command |= (width < 15) << bits
                bits += 1
                if bits == 8:
                    self.commands.append(command)
                    if command == 0x33:
                        out = [d >> k & 1 for d in self.ident for k in range(8)]


@cocotb.test()
async def cross_sdq_host_corners(dut):
    """Reset, Read ID and 8 bytes, against devices at the corners of presence
    and data hold time, one after the other on one queue."""
    r = rng('sdq host')
    b, _ = await bench(dut, 0, 'sdq_host.cham')
    ident = [0x09] + [r.choice((0, 0xFF, r.randrange(256))) for _ in range(6)]
    ident.append(crc8(ident))
    d = Device(b, ident)
    await b.start(0)
    for delay, width, hold in ((15, 60, 17), (60, 240, 60), (15, 240, 60), (60, 60, 17)):
        d.delay, d.width, d.hold = delay, width, hold
        d.commands.clear()
        got = []

        async def collect():
            got.extend(await b.get(0, 10))
        task = cocotb.start_soon(collect())
        await b.put(0, [0x100, 0x33] + [0xFF] * 8)
        await task
        assert got == [0x101, 0x33] + ident, (delay, width, hold, [hex(g) for g in got])
        assert d.commands == [0x33]


@cocotb.test()
async def cross_sdq_host_slots(dut):
    """Every written bit: a 0 low for 60 us or more, a 1 for 1 to 15 us, slots
    of 60 to 120 us, and 1 us of recovery, also from one byte to the next."""
    r = rng('sdq slots')
    b, _ = await bench(dut, 0, 'sdq_host.cham')
    data = [0, 0xFF, 0x55, 0xAA] + [r.randrange(256) for _ in range(3)]
    d = Device(b, [])
    await b.start(0)
    got = []

    async def collect():
        got.extend(await b.get(0, len(data) + 1))
    task = cocotb.start_soon(collect())
    await b.put(0, [0x100] + data)
    await task
    assert got == [0x101] + data
    await b.wait(100)
    bits = [v >> k & 1 for v in data for k in range(8)]
    lows, starts = d.lows[-len(bits):], d.starts[-len(bits):]
    for k, (bit, low) in enumerate(zip(bits, lows)):
        assert 1 <= low <= 15 if bit else 60 <= low < 120, (k, bit, low)
    for k, (x, y) in enumerate(zip(starts, starts[1:])):
        assert y - x >= 60 and y - x - lows[k] >= 1, (k, y - x)
    first = [t for t in d.starts if t > d.up][0]
    assert first - d.up + d.delay + d.width >= 480, 'high time of the reset'


@cocotb.test()
async def cross_sdq_host_no_device(dut):
    """No device, a short on the line that ends, then a device that is
    plugged in later."""
    b, _ = await bench(dut, 0, 'sdq_host.cham')
    d = Device(b, [1, 2, 3, 4, 5, 6, 7, 8])
    d.alive = False
    await b.start(0)
    await b.put(0, [0x100, 0x100])
    assert await b.get(0, 2) == [0x103, 0x103]
    b.drive(BUS, 0)
    await b.put(0, [0x100])
    assert await b.get(0, 1) == [0x100]
    b.drive(BUS, None)
    await b.wait(500)
    d.alive = True
    await b.put(0, [0x100, 0x33])
    assert await b.get(0, 2) == [0x101, 0x33]


class Host:
    def __init__(self, b, one=6, zero=65, slot=75, sample=13):
        self.b, self.one, self.zero, self.slot, self.sample = b, one, zero, slot, sample

    async def reset(self, low=500):
        """The time to the presence pulse and its length."""
        b = self.b
        b.drive(BUS, 0)
        await b.wait(low)
        b.drive(BUS, None)
        after = await b.until(BUS, 0, 480)
        if after is None:
            return None
        width = await b.until(BUS, 1, 480)
        await b.wait(480 - after - width)
        return after, width

    async def bit(self, v):
        b = self.b
        low = self.one if v else self.zero
        b.drive(BUS, 0)
        await b.wait(low)
        b.drive(BUS, None)
        if not v:
            await b.wait(self.slot - low)
            return 0
        await b.wait(max(0.1, self.sample - low))
        got = b.pin(BUS)
        await b.wait(self.slot - max(low + .1, self.sample))
        return got

    async def byte(self, v=0xFF):
        got = 0
        for k in range(8):
            got |= await self.bit(v >> k & 1) << k
        return got


async def device(dut, r):
    b, prog = await bench(dut, 1, 'sdq_device.cham')
    ident = [r.randrange(256) for _ in range(8)]
    await b.spi.write(prog.labels['id'], [int.from_bytes(bytes(ident[k:k + 4]), 'little')
                                          for k in (0, 4)])
    await b.start(1)
    await b.wait(100)
    return b, ident


@cocotb.test()
async def cross_sdq_device_hosts(dut):
    """Hosts at the corners: strobes of 2 and 15 us, zeros of 60 and 115 us,
    slots of 64 and 120 us, resets of 480 us and of 5 ms."""
    r = rng('sdq device')
    b, ident = await device(dut, r)
    for one, zero, slot, sample, low in ((2, 60, 64, 14, 480), (6, 115, 120, 13, 5000),
                                         (13, 60, 64, 14.5, 960)):
        h = Host(b, one, zero, slot, sample)
        after, width = await h.reset(low)
        assert 15 <= after <= 60 and 60 <= width <= 240, (after, width)
        assert await h.byte(0x33) == 0x33
        got = [await h.byte() for _ in range(8)]
        assert got == ident, (one, zero, slot, got, ident)


@cocotb.test()
async def cross_sdq_device_restart(dut):
    """A reset ends everything: after some bits of a command, in the middle of
    the ID, after another command, and twice in a row. Then the ID is whole.
    A command for somebody else is answered by nobody."""
    r = rng('sdq restart')
    b, ident = await device(dut, r)
    h = Host(b)
    for cut in (1, 7, 8 + r.randrange(1, 64), 72, 0):
        assert await h.reset()
        for k in range(cut):
            await h.bit(0x33 >> k & 1 if k < 8 else 1)
        assert await h.reset(), cut
        await h.byte(0x33)
        assert [await h.byte() for _ in range(8)] == ident, cut
    assert await h.reset()
    await h.byte(0x55)                          # Match ID, for another device
    assert [await h.byte(v) for v in (0xFF, 0xFF, 0x33, 0xFF)] == [0xFF, 0xFF, 0x33, 0xFF]
    assert await h.reset()
    await h.byte(0xCC)
    level = await b.rx_level(1)
    if level:
        await b.get(1, level)
    data = [r.randrange(256) for _ in range(4)]
    for v in data:
        await h.byte(v)
        assert await b.get(1, 1) == [v]
