"""Second test of programs/ook. The programs and their first test were not opened,
only the comment blocks at their top (docs/draw/second-tests.md).

There is no standard. Manchester code: a 1 is high then low, each bit has an edge
in its middle."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

BIT = 16.0          # the README: 62 kbit/s
HOST = 60           # us for each word of the host


def send_words(bits):
    return [len(bits) - 1] + [sum(x << 31 - i for i, x in enumerate(bits[k:k + 32])) for k in range(0, len(bits), 32)]


def halves(bits):
    return [h for bit in bits for h in ((1, 0) if bit else (0, 1))]


async def host_side(b, engine, got):
    while True:
        got += await b.get(engine, 1, 1e6)


def check(got, sent):
    """The words of the comment block: 32 bits in each, the rest with one 0 more, the
    number."""
    found = list(got)
    for bits in sent:
        number, bits = len(bits) - 1, bits[1:] + [0]
        full = len(bits) // 32
        wanted = [sum(x << n - 1 - i for i, x in enumerate(part)) for part in
                  [bits[32 * k:32 * k + 32] for k in range(full)] + [bits[32 * full:]] for n in [len(part)]]
        words, found = found[:full + 2], found[full + 2:]
        assert len(words) == full + 2, 'words are missing: %s' % words
        assert words == wanted + [number], ([hex(w) for w in words], [hex(w) for w in wanted], number)
    assert not found, 'more words: %s' % [hex(w) for w in found]


async def receiver(b, pin, *more):
    await b.load(1, 'ook/ook_rx.cham', BIT / 16, base=0x100, ins=[pin], in_right=False, autopush=True)
    await b.start(1, *more)            # before host_side, which uses the SPI too
    got = []
    cocotb.start_soon(host_side(b, 1, got))
    return got


def frames(r):
    """The first bit is a 1. Lengths around the words of 32 bits."""
    return [[1], [1, 1], [1, 0], [1] * 31, [1] + [0] * 32, [1, 0] * 17] + [
        [1] + [r.randrange(2) for _ in range(n)] for n in (33, 30, 5)]


@cocotb.test()
async def cross_ook_send(dut):
    """The halves of each bit, with the line low before and after."""
    b, r = Bench(dut, await reset(dut)), rng('send')
    await b.load(0, 'ook/ook_tx.cham', BIT / 8, outs=[out(0)], out_right=False, autopull=True)
    await b.start(0)
    for bits in frames(r)[:8]:
        await b.wait(3 * BIT)
        start = b.us()
        await b.put(0, send_words(bits))
        await b.wait((len(bits) + 3) * BIT)
        edges = b.edges(out(0), start)[1:]
        wanted, level = [], 0
        for k, h in enumerate(halves(bits) + [0]):
            if h != level:
                wanted.append((k * BIT / 2, h))
            level = h
        shift = edges[0][0] - wanted[0][0]
        assert len(edges) == len(wanted), (len(bits), len(edges), len(wanted))
        for (t, x), (u, y) in zip(edges, wanted):
            assert x == y and abs(t - shift - u) < .1, (bits, t - shift, u)


@cocotb.test()
async def cross_ook_queued(dut):
    """Frames queued together, from the chip's sender to its receiver: they have
    to come out as that many frames."""
    b, r = Bench(dut, await reset(dut)), rng('queued')
    await b.load(0, 'ook/ook_tx.cham', BIT / 8, outs=[out(0)], out_right=False, autopull=True)
    b.drive(ui(0), 0)

    async def wire():
        while True:
            b.drive(ui(0), b.pin(out(0)))
            await b.changed.wait()
    cocotb.start_soon(wire())
    got = await receiver(b, ui(0), 0)
    await b.wait(3 * BIT)
    sent = [[1] + [r.randrange(2) for _ in range(n)] for n in (39, 12, 20, 13)] + [[1, 0] * 6, [1] * 12]
    await b.put(0, [w for bits in sent for w in send_words(bits)])
    await b.wait(8 * BIT + 10 * HOST)
    check(got, sent)


@cocotb.test()
async def cross_ook_receive(dut):
    """A sender that is 8 % fast or slow, or has edges that are up to 1/20 bit off, and
    2 bits of low between two frames, or more when the host needs the time."""
    r = rng('receive')
    await receive(dut, r, frames(r))


@cocotb.test()
async def cross_ook_receive_32(dut):
    """32 bits, so 31 after the first: one full word, an empty one, then the number."""
    r = rng('receive 32')
    await receive(dut, r, [[1] + [r.randrange(2) for _ in range(31)], [1, 0, 1, 1]])


@cocotb.test()
async def cross_ook_receive_uneven(dut):
    """A radio receiver that makes each high shorter by 0.17 bits and each low longer. The one behind a
    PCR800 rain sensor did that: highs of 340 us and lows of 620 us, where 488 is
    right (docs/recordings.md)."""
    r = rng('uneven')
    await receive(dut, r, [[1] * 8 + [r.randrange(2) for _ in range(n)] for n in (60, 20, 20)],
                  late=.17, rates=(1, 1, 1))


async def receive(dut, r, sent, late=0, rates=(1, .92, 1.08)):
    """`late`: how much later than right the line rises, in bits."""
    b = Bench(dut, await reset(dut))
    b.drive(ui(0), 0)
    got = await receiver(b, ui(0))
    await b.wait(3 * BIT)
    for n, bits in enumerate(sent):
        bit = BIT * rates[n % 3]
        start = b.us()
        for k, h in enumerate(halves(bits)):
            jitter = r.uniform(-.05, .05) * bit if n > 4 and bit == BIT and k else 0
            await b.wait(max(0, start + (k / 2 + (late if h else 0)) * bit + jitter - b.us()))
            b.drive(ui(0), h)
        await b.wait(max(0, start + len(bits) * bit - b.us()))
        b.drive(ui(0), 0)
        await b.wait(max(2 * BIT, 3 * HOST - len(bits) * BIT))
    await b.wait(8 * BIT + 3 * HOST)
    check(got, sent)
