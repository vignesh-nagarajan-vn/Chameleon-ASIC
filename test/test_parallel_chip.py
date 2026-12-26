"""An 8-bit parallel synchronous bus through the chip pins (public draw #8):
the chip as sender with its own clock, and as receiver of a bench sender."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, out, ui, rng, stack, refused

SIGROK_ID = 'parallel'
RATE = 30e6
DATA = tuple(bidir(k) for k in range(8))
CHANNELS = dict([('clk', 8)] + [('d%d' % k, k) for k in range(8)])


def check(samples, data, endian='little'):
    """Items and 2-item words. The last word has no end for the decoder."""
    ann = stack([(SIGROK_ID, {'wordsize': 2, 'endianness': endian})], samples, RATE, CHANNELS)
    items = [int(d[1][0], 16) for _, _, d in ann if d[0] == 0]
    words = [int(d[1][0], 16) for _, _, d in ann if d[0] == 1]
    assert items == data[:len(items)] and len(items) >= len(data) - 1, (items, data)
    want = [x | y << 8 if endian == 'little' else x << 8 | y for x, y in zip(data[::2], data[1::2])]
    assert words == want[:len(words)] and len(words) >= len(want) - 1, (words, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_parallel_send_and_negative(dut):
    """Bursts of 4 items at 1.875 million items per second."""
    b, r = DrawBench(dut, await reset(dut)), rng('send')
    clk = out(0)
    await b.load(2, 'parallel/parallel_clock.cham', 1 / 15, base=0x20, outs=(clk,))
    await b.load(1, 'parallel/parallel_tx.cham', 1 / 15, outs=DATA, autopull=True)
    await b.start(2, 1)
    data = [r.randrange(256) for _ in range(64)]
    await b.put(1, [int.from_bytes(bytes(data[k:k + 4]), 'little') for k in range(0, 64, 4)])
    await b.wait(10)
    pins = DATA + (clk,)
    for endian in ('little', 'big'):
        check(b.samples(pins, RATE), data, endian)
    # Data is stable from 100 ns before to 200 ns after the clock edge.
    rises = [t for t, v in b.edges(clk) if v]
    assert len(rises) == 64
    changes = [t for p in DATA for t, _ in b.edges(p)[1:]]
    assert all(not -0.1 < t - e < 0.2 for t in changes for e in rises)
    assert min(y - x for x, y in zip(rises, rises[1:])) < 0.54
    wrong = data[:9] + [data[9] ^ 0x10] + data[10:]
    dut._log.info(refused(check, b.samples(pins, RATE), wrong))
    dut._log.info(refused(check, b.samples(pins, RATE, flip=[(DATA[2], rises[20] - 0.05,
                                                             rises[20] + 0.05)]), data))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_parallel_receive(dut):
    """64 items at 2 million per second, an uneven clock, 100 ns of hold."""
    b, r = DrawBench(dut, await reset(dut)), rng('receive')
    clk = ui(0)
    b.drive(clk, 0)
    for e, base, pins in ((1, 0, DATA[:4]), (2, 0x20, DATA[4:])):
        await b.load(e, 'parallel/parallel_rx.cham', 1 / 15, base=base, ins=pins + (clk,),
                     autopush=True)
    await b.start(1, 2)
    data = [r.randrange(256) for _ in range(64)]
    tasks = [cocotb.start_soon(b.get(e, 8)) for e in (1, 2)]
    for n, item in enumerate(data):
        for k in range(8):
            b.drive(DATA[k], item >> k & 1)
        await b.wait(0.05)
        b.drive(clk, 1)
        await b.wait(0.15 + 0.1 * r.random())
        b.drive(clk, 0)
        await b.wait(0.2 + 0.1 * r.random())
        if n % 8 == 7:
            await b.wait(45)                      # the host empties the FIFOs
    low, high = [await t for t in tasks]
    got = [(low[k // 8] >> 4 * (k % 8) & 15) | (high[k // 8] >> 4 * (k % 8) & 15) << 4
           for k in range(64)]
    assert got == data, (got, data)
    check(b.samples(DATA + (clk,), RATE), data)
