"""XY2-100 through the chip pins (public draw #45), at 2 MHz: the chip as the
controller of a scanner, then as the scanner."""

import cocotb

from test import reset
from draw_bench import DrawBench, bits, number, out, ui, rng, stack, named, refused

SIGROK_ID = 'xy2_100'
RATE = 60e6
BIT = 0.5                                      # us


def channel(position):
    """20 bits: type 001, 16 bits, even parity."""
    data = [0, 0, 1] + bits(position & 0xFFFF, 16)
    return data + [sum(data) % 2]


def check(samples, data, want):
    """`want`: the positions in their order; each can come more than once."""
    ann = named(SIGROK_ID, stack([(SIGROK_ID, {})], samples, RATE,
                                 {'clk': 0, 'sync': 1, 'data': data}), 'position', 'parity')
    places, parities = ([t for n, t in ann if n == name] for name in ('position', 'parity'))
    changes = [t for k, t in enumerate(places) if not k or places[k - 1] != t]
    assert changes == ['%d' % v for v in want] and set(parities) == {'OK'}, (changes, parities)


def places(r, count):
    return [(r.randrange(-32768, 32768), r.randrange(-32768, 32768)) for _ in range(count)]


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_xy2_100_send_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('send')
    lines = clk, sync, x, y = tuple(out(k) for k in range(4))
    prog = await b.load(1, 'xy2_100/xy2_100_tx.cham', 1 / 14, outs=lines, out_base=1)
    want = places(r, 4)

    async def store(place, where):
        items = [int(k < 19) | v << 1 | w << 2
                 for k, (v, w) in enumerate(zip(channel(place[0]), channel(place[1])))]
        await b.spi.write(prog.labels['frames'] + where, [
            sum(v << 3 * n for n, v in enumerate(items[k:k + 10])) for k in (0, 10)])
    await store(want[0], 0)
    await b.start(1)
    await b.wait(25)
    for k, place in enumerate(want[1:]):
        await store(place, 2 * (~k & 1))
        await b.put(1, [2 * (~k & 1)])
        await b.wait(25)
    edges = [t for t, _ in b.edges(clk, b.begin + 2)[1:]]
    periods = [q - p for p, q in zip(edges, edges[2:])]
    assert 0.46 < min(periods) and max(periods) < 0.54, (min(periods), max(periods))
    assert abs((edges[-1] - edges[0]) / (len(edges) - 1) - BIT / 2) < 0.003
    samples = b.samples(lines, RATE)
    check(samples, 2, [p[0] for p in want])
    check(samples, 3, [p[1] for p in want])
    dut._log.info(refused(check, samples, 2, [p[1] for p in want]))
    low = [t for t, v in b.edges(sync, b.begin)[1:] if v][1]
    at = low + 8 * BIT + 0.1
    dut._log.info(refused(check, b.samples(lines, RATE, flip=[(x, at, at + 0.35)]), 2,
                          [p[0] for p in want]))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_xy2_100_receive(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('receive')
    lines = clk, sync, x, y = tuple(ui(k) for k in range(4))
    for pin in lines:
        b.drive(pin, 0)
    prog = await b.load(2, 'xy2_100/xy2_100_rx.cham', 1 / 15, ins=lines, in_base=2)
    await b.spi.write(prog.labels['first'] + 1, [0])   # the host SPI reads one word ahead
    await b.start(2)
    await b.wait(1)
    b.begin = b.us()
    want, now = places(r, 4), {'place': (0, 0)}

    async def controller():
        while True:
            for k, (v, w) in enumerate(zip(*map(channel, now['place']))):
                for pin, level in ((clk, 1), (sync, int(k < 19)), (x, v), (y, w)):
                    b.drive(pin, level)
                await b.wait(BIT / 2)
                b.drive(clk, 0)
                await b.wait(BIT / 2)
    cocotb.start_soon(controller())
    for place in want:
        now['place'] = place
        await b.wait(21)
        await b.get(2, 3)                      # two old words, then a new one
        tail = (await b.get(2, 1))[0]
        head = (await b.spi.read(prog.labels['first'], 1))[0]
        pairs = [head >> k & 1 for k in range(32)] + [tail >> k & 1 for k in range(24, 32)]
        assert (pairs[0::2], pairs[1::2]) == (channel(place[0]), channel(place[1])), pairs
        assert number(pairs[6:38:2]) == place[0] & 0xFFFF
    samples = b.samples(lines, RATE)
    check(samples, 2, [p[0] for p in want])
    check(samples, 3, [p[1] for p in want])
