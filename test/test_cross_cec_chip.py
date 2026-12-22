"""Cross test of programs/cec (sealed list #2), written without its .cham
files or its chip test. Source: search extracts of the Wikipedia article on
CEC and of an ST training document (start bit 3.7 ms low in 4.5 ms, data bit
2.4 ms, a polling message is a header alone, a broadcast is refused by a low
acknowledge) and general knowledge of the acknowledge timing."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui


BUS = bidir(0)
SENT, NOT_ACKNOWLEDGED = 0, 1


async def bench(dut, tx=False, rx=None):
    b = Bench(dut, await reset(dut), scale=250, od=[BUS])
    pins = dict(outs=[BUS], ins=[BUS], od=[BUS])
    if tx:
        await b.load(0, 'cec/cec_tx.cham', 150, out_right=False, pull_bits=16, **pins)
        await b.start(0)
    if rx is not None:
        await b.load(1, 'cec/cec_rx.cham', 50, base=0x100, in_right=False, **pins)
        await b.start(1)
        await b.put(1, [rx])
    return b


async def low(b, us, total):
    b.drive(BUS, 0)
    await b.wait(us)
    b.drive(BUS, None)
    await b.wait(total - us)


async def send(b, blocks, scale=1.0):
    """A frame from the test. Returns (level of each acknowledge bit at its
    sample point, us that the chip held it low)."""
    await low(b, 3700 * scale, 4500 * scale)
    acks = []
    for n, value in enumerate(blocks):
        bits = [value >> k & 1 for k in range(7, -1, -1)] + [int(n == len(blocks) - 1)]
        for v in bits:
            await low(b, (600 if v else 1500) * scale, 2400 * scale)
        begin = b.us()
        b.drive(BUS, 0)
        await b.wait(600 * scale)
        b.drive(BUS, None)
        await b.wait(450 * scale)
        level = b.pin(BUS)
        await b.until(BUS, 1)
        acks.append((level, b.us() - begin))
        await b.wait(max(1, 2400 * scale - (b.us() - begin)))
    return acks


@cocotb.test()
async def cross_cec_follower(dut):
    """A poll, a broadcast, a frame for another device, and frames 3 bit
    periods apart. Acknowledge is low until 1.3 to 1.7 ms, and a broadcast is
    not pulled low."""
    r = rng('cec follower')
    b = await bench(dut, rx=4)
    words = cocotb.start_soon(b.get(1, 6, timeout=9e5))
    await b.wait(17000)
    data = r.randrange(256)
    acks = await send(b, [0x04])
    assert acks[0][0] == 0 and 1300 <= acks[0][1] <= 1700, acks
    await b.wait(3 * 2400)
    assert [a for a, _ in await send(b, [0x05, 0x36])] == [1, 1]
    await b.wait(3 * 2400)
    assert [a for a, _ in await send(b, [0x0F, data])] == [1, 1]
    await b.wait(3 * 2400)
    acks = await send(b, [0x04, 0xFF, 0x00], scale=0.95)
    assert all(a == 0 and 1250 <= w <= 1700 for a, w in acks), acks
    assert await words == [1 << 9 | 0x04 << 1 | 1, 1 << 9 | 0x0F << 1, data << 1 | 1,
                           1 << 9 | 0x04 << 1, 0xFF << 1, 0x00 << 1 | 1]


@cocotb.test()
async def cross_cec_unregistered(dut):
    """Address 15: broadcasts are read, frames for a device are not
    acknowledged and give no word."""
    b = await bench(dut, rx=15)
    words = cocotb.start_soon(b.get(1, 2, timeout=9e5))
    await b.wait(17000)
    assert [a for a, _ in await send(b, [0x04, 0x36])] == [1, 1]
    await b.wait(5 * 2400)
    assert [a for a, _ in await send(b, [0x4F, 0x85])] == [1, 1]
    assert await words == [1 << 9 | 0x4F << 1, 0x85 << 1 | 1]


@cocotb.test()
async def cross_cec_initiator(dut):
    """A poll that is acknowledged, a poll that is not, a broadcast that a
    follower refuses, and a good frame behind them. Bit times are in the
    limits and 7 bit periods are free before each frame."""
    b = await bench(dut, tx=True)
    words = cocotb.start_soon(b.get(0, 4, timeout=9e5))
    eom, high = 0x80, 0x40
    cocotb.start_soon(b.put(0, [0x0500 | eom, 0x0600 | eom, 0x0F00 | high, 0x3600 | eom | high,
                                0x0500, 0xA500 | eom]))
    plan = [([0x05], [1]), ([0x06], [0]), ([0x0F], [1]), ([0x05, 0xA5], [1, 1])]
    free = b.us()
    for blocks, pull in plan:
        assert await b.until(BUS, 0, 60000) is not None
        assert b.us() - free >= 7 * 2400 * 0.97 or blocks == [0x05], b.us() - free
        width = await b.until(BUS, 1)
        assert 3500 <= width <= 3900, width
        rest = await b.until(BUS, 0, 9000)
        assert 4300 <= width + rest <= 4700, width + rest
        for want, ack in zip(blocks, pull):
            bits = []
            for k in range(10):
                begin = b.us()
                if k == 9 and ack:
                    b.drive(BUS, 0)
                    await b.wait(1500)
                    b.drive(BUS, None)
                await b.until(BUS, 1)
                width = b.us() - begin
                if k < 9:
                    assert 400 <= width <= 800 or 1300 <= width <= 1700, (k, width)
                    bits.append(int(width < 1000))
                free = b.us()
                if k < 9 or len(blocks) > 1 and want == blocks[0]:
                    assert await b.until(BUS, 0, 4000) is not None, (blocks, k)
                    assert 2050 <= b.us() - begin <= 2750, b.us() - begin
            assert sum(v << 8 - i for i, v in enumerate(bits)) >> 1 == want, bits
    assert await words == [SENT, NOT_ACKNOWLEDGED, NOT_ACKNOWLEDGED, SENT]
