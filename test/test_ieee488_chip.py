"""IEEE-488 (GPIB) through the chip pins (public draw #40): the chip as
controller and talker for a listener of the bench, then as listener."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, out, ui, rng, stack, named, refused

SIGROK_ID = 'ieee488'
RATE = 15e6
DIO = tuple(bidir(k) for k in range(8))
SAMPLED = {'dio%d' % (k + 1): k for k in range(8)}
UNLISTEN, UNTALK, CLEAR = 0x3F, 0x5F, 0x14
CLASSES = ('cmd', 'laddr', 'taddr', 'data', 'eoi', 'text', 'warning')


def message(r):
    """(byte, EOI, ATN): device 1 clears, talks to device `to` and says a word."""
    to, text = r.randrange(2, 30), [r.randrange(97, 123) for _ in range(5)] + [10]
    items = [(v, 0, 1) for v in (CLEAR, UNLISTEN, 0x40 | 1, 0x20 | to)]
    items += [(v, int(k == len(text) - 1), 0) for k, v in enumerate(text)]
    items += [(UNTALK, 0, 1)]
    said = ''.join(map(chr, text[:-1]))
    want = [('cmd', 'Device Clear'), ('cmd', 'Unlisten'), ('taddr', 'Talk 1'),
            ('laddr', 'Listen %d' % to), *(('data', c) for c in said), ('data', '[LF]'),
            ('eoi', 'EOI'), ('text', said + '[LF]'), ('cmd', 'Untalk')]
    return items, want


def check(samples, channels, want):
    ann = named(SIGROK_ID, stack([(SIGROK_ID, {})], samples, RATE, {**SAMPLED, **channels}),
                *CLASSES)
    assert sorted(ann) == sorted(want) and [a for a in ann if a[0] == 'data'] == [
        a for a in want if a[0] == 'data'], (ann, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ieee488_talk_and_negative(dut):
    dav, eoi, atn, nrfd, ndac = lines = out(0), out(1), out(2), ui(0), ui(1)
    b, r = DrawBench(dut, await reset(dut)), rng('talk')
    items, want = message(r)
    b.drive(nrfd, 0)
    b.drive(ndac, 0)
    seen, settle = [], []

    async def listener():
        while True:
            await b.until(dav, 1)
            b.drive(ndac, 0)
            await b.wait(r.uniform(0.2, 9))    # a slow listener holds the bus
            b.drive(nrfd, 1)
            await b.until(dav, 0)
            changed = max([t for p in DIO + (eoi, atn) for t, _ in b.edges(p, b.begin)[1:]]
                          or [b.begin])
            settle.append(b.us() - changed)
            b.drive(nrfd, 0)
            await b.wait(r.uniform(0.2, 9))
            seen.append((sum((1 - b.pin(p)) << k for k, p in enumerate(DIO)), 1 - b.pin(eoi),
                         1 - b.pin(atn)))
            b.drive(ndac, 1)
    await b.load(1, 'ieee488/gpib_source.cham', 1 / 15, outs=(dav, eoi, atn), ins=(nrfd, ndac))
    await b.load(2, 'ieee488/gpib_dio.cham', 1 / 15, base=0x40, outs=DIO)
    await b.start(1, 2)
    await b.wait(1)
    b.begin = b.us()
    cocotb.start_soon(listener())
    for byte, end, command in items:
        await b.put(2, [byte ^ 0xFF])
        await b.put(1, [3 - end - 2 * command])
    while len(seen) < len(items):
        await b.wait(1)
    await b.wait(20)
    assert seen == items, (seen, items)
    # IEEE 488.1: DAV comes at least 2 us after the data (T1, open collector).
    assert min(settle) >= 2, settle
    channels = {'dav': 8, 'eoi': 9, 'atn': 10, 'nrfd': 11, 'ndac': 12}
    pins = DIO + tuple(lines)
    samples = b.samples(pins, RATE)
    check(samples, channels, want)
    dut._log.info(refused(check, samples, channels, want[:-1] + [('cmd', 'Unlisten')]))
    low = [t for t, v in b.edges(dav, b.begin)[1:] if not v][4]
    dut._log.info(refused(check, b.samples(pins, RATE, flip=[(DIO[1], low - 0.5, low + 0.5)]),
                          channels, want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ieee488_listen(dut):
    dav, eoi, atn, nrfd, ndac = lines = ui(0), ui(1), ui(2), out(3), out(4)
    b, r = DrawBench(dut, await reset(dut)), rng('listen')
    items, want = message(r)
    # Not engine 1: after a reset it is on the uio pins.
    for pin in DIO + (dav, eoi, atn):
        b.drive(pin, 1)
    await b.load(3, 'ieee488/gpib_acceptor.cham', 1 / 15, outs=(nrfd, ndac), ins=(dav,))
    await b.load(2, 'ieee488/gpib_take.cham', 1 / 15, base=0x40, ins=DIO, in_right=False)
    await b.start(2, 3)
    await b.wait(1)
    b.begin = b.us()

    async def talker():
        for byte, end, command in items:
            for k, pin in enumerate(DIO):
                b.drive(pin, 1 - (byte >> k & 1))
            b.drive(eoi, 1 - end)
            b.drive(atn, 1 - command)
            await b.wait(2)
            await b.until(nrfd, 1)
            assert b.pin(ndac) == 0
            b.drive(dav, 0)
            await b.until(ndac, 1)
            assert b.pin(nrfd) == 0
            b.drive(dav, 1)
            await b.wait(0.1)
    cocotb.start_soon(talker())
    got = [v ^ 0xFF for v in await b.get(2, len(items))]
    assert got == [i[0] for i in items], got
    await b.wait(20)
    check(b.samples(DIO + tuple(lines), RATE),
          {'dav': 8, 'eoi': 9, 'atn': 10, 'nrfd': 11, 'ndac': 12}, want)
