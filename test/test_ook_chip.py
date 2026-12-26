"""On-off keying with Manchester code through the chip pins (public draw
#25): sender and receiver, for both kinds of preamble of the decoder."""

import cocotb

from test import reset
from draw_bench import DrawBench, rng, stack, named, refused
from draw_ook import OokLink, ook_sender, KEY, SLICER

SIGROK_ID = 'ook'
RATE = 4e6
BIT = 16.0                                     # us; real sensors use about 1000


def frames(r):
    """A preamble of ones (short pulses) and one of 1010 (long pulses)."""
    return [([1] * 12 + [0] + [r.randrange(2) for _ in range(r.randrange(24, 40))], '1111'),
            ([1, 0] * 6 + [0] + [r.randrange(2) for _ in range(r.randrange(24, 40))], '1010')]


def check(samples, data, preamble):
    got = ''.join(t for _, t in named(SIGROK_ID, stack(
        [(SIGROK_ID, {'preamble': preamble})], samples, RATE, {'data': 0}), preamble))
    want = ''.join(map(str, data))
    # Its first pulse is not a bit with the 1010 preamble, and a last 0 has no
    # edge that ends it. After a last 1, 0 it may print one bit of the pause.
    got = got.strip('E')
    whole = got in want or want.endswith(got[:-1])
    assert len(got) >= len(want) - 2 and whole and len(got) > 20, (got, want)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_ook_send_and_negative(dut):
    b = DrawBench(dut, await reset(dut))
    link = await OokLink(b, BIT).open()
    for data, preamble in frames(rng('send')):
        begin = b.us()
        await link.send(data)
        await b.wait(len(data) * BIT + 8 * BIT)
        samples = b.samples((KEY,), RATE, start=begin)
        check(samples, data, preamble)
        wrong = data[:-10] + [1 - data[-10]] + data[-9:]
        dut._log.info(refused(check, samples, wrong, preamble))
        at = b.edges(KEY, begin)[0][0] + (len(data) - 10) * BIT
        dut._log.info(refused(check, b.samples((KEY,), RATE, start=begin,
                                               flip=[(KEY, at, at + BIT)]), data, preamble))


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_ook_receive(dut):
    b = DrawBench(dut, await reset(dut))
    link = await OokLink(b, BIT).open()
    for data, preamble in frames(rng('receive')):
        begin = b.us()
        reader = cocotb.start_soon(link.receive(data))
        await b.wait(4 * BIT)
        await ook_sender(b, SLICER, data, BIT)
        assert await reader == data
        await b.wait(8 * BIT)
        check(b.samples((SLICER,), RATE, start=begin), data, preamble)
