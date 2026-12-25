"""The 32-bit synchronous serial interface through the chip pins (public draw
#47): messages of 64 bytes in both directions at once, and ACK frames."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, texts,
                        refused)

SIGROK_ID = 'ssi32'
RATE = 16e6
SIZE = 64


def check(samples, want):
    got = texts(stack([('spi', {}), (SIGROK_ID, {'msgsize': SIZE})], samples, RATE, SPI_CHANNELS))
    assert got == want, (got, want)


def message(r):
    """Control byte, unit, size and check byte, then data and filling."""
    count = r.randrange(1, 9) * 4
    head = [r.randrange(128), r.randrange(8), count, r.randrange(256)]
    data = [r.randrange(256) for _ in range(count)]
    line = 'CTRL:0x%02x, LUN:0x%02x, SIZE:0x%02x, CRC:0x%02x, DATA:0x%s' % (*head, bytes(data).hex())
    return head + data + [0] * (SIZE - 4 - count), line


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ssi32_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('ssi32')
    (ours, sent), (theirs, back) = message(r), message(r)
    acks = [0x80 | r.randrange(128), 0x80 | r.randrange(128)]
    replies = [theirs, [acks[1], 0, 0, 0]]
    seen = []

    def device(got):
        if got is None:
            return None
        if not got:
            seen.append([])
        else:
            seen[-1] = list(got)
        reply = replies[len(seen) - 1]
        return reply[len(got)] if len(got) < len(reply) else 0
    cocotb.start_soon(spi_device(b, device))
    link = await SpiLink(b).open(2.0)
    got = await link.many([ours, [acks[0], 0, 0, 0]])
    assert got == [theirs, [acks[1], 0, 0, 0]] and seen == [ours, [acks[0], 0, 0, 0]], (got, seen)
    want = ['> ' + sent, '< ' + back, '> ACK:0x%02x' % acks[0], '< ACK:0x%02x' % acks[1]]
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['< ACK:0x%02x' % (acks[1] ^ 1)]))
    at = [t for t, v in b.edges(SPI_PINS[0], b.begin)[1:] if v][8 * 5]       # in the data
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[2], at - 0.1, at + 0.1)]), want))
