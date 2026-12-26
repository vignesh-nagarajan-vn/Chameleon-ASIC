"""Second test of programs/ieee488. The programs and their first test were not
opened, only the README and the comment blocks at their top
(docs/draw/second-tests.md).

Source: J. R. Drummond, "Parallel communications", University of Toronto 1997,
pages 57 to 61: the events t1 to t14 of the three-wire handshake, with several
acceptors on wired-or lines. All lines are true when low."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui

DIO = [bidir(k) for k in range(8)]
TICK = 1 / 15


@cocotb.test()
async def cross_ieee488_talk(dut):
    """The chip talks to three acceptors that are fast, slow and very slow. Command
    bytes with ATN, data, the last byte with EOI."""
    b, r = Bench(dut, await reset(dut), od=DIO), rng('talk')
    dav, eoi, atn, nrfd, ndac = out(0), out(1), out(2), ui(0), ui(1)
    acceptors = [[1, 0], [1, 0], [1, 0]]        # NRFD and NDAC of each, 0 is true

    def wires():
        for k, pin in enumerate((nrfd, ndac)):
            level = int(all(a[k] for a in acceptors))
            if b.pin(pin) != level:
                b.drive(pin, level)
    wires()
    taken = [[], [], []]

    async def acceptor(n, slow):
        me = acceptors[n]
        while True:
            me[0] = 1                           # ready
            wires()
            await b.until(dav, 0)
            await b.wait(r.uniform(.02, slow))
            me[0] = 0                           # t2: no longer ready, then it takes the byte
            wires()
            await b.wait(r.uniform(.02, slow))
            taken[n].append((sum((1 - b.pin(p)) << k for k, p in enumerate(DIO)), b.pin(eoi), b.pin(atn)))
            me[1] = 1                           # t3
            wires()
            await b.until(dav, 1)
            await b.wait(r.uniform(.02, slow))
            me[1] = 0                           # t5
            wires()
            await b.wait(r.uniform(.02, slow))
    await b.load(0, 'ieee488/gpib_source.cham', TICK, outs=[dav, eoi, atn], ins=[nrfd, ndac])
    await b.load(1, 'ieee488/gpib_dio.cham', TICK, base=0x100, outs=DIO, od=DIO)
    await b.start(1, 0)
    await b.wait(3)
    assert b.pin(dav) == 1
    for n, slow in enumerate((.1, 2, 9)):
        cocotb.start_soon(acceptor(n, slow))
    start = b.us()
    items = [(x, 1, 0) for x in (0x3F, 0x24, 0x45)] + [(x, 1, 1) for x in (0, 255, 255, *r.randbytes(9))]
    items.append((0x0A, 0, 1))
    for byte, e, a in items:
        await b.put(1, [byte ^ 0xFF])
        await b.put(0, [e | a << 1])
    await b.wait(60)
    for got in taken:
        assert got == items, (got, items)
    rows = [(t / 1e6, v) for t, v in b.trace if t / 1e6 >= start]
    data = eoi, atn, *DIO
    moved, valid = -9, False
    for (_, x), (t, y) in zip(rows, rows[1:]):
        change = x ^ y
        if any(change >> p & 1 for p in data):
            assert not valid, 'data moves while DAV is true at %.2f us' % t
            moved = t
        if change >> dav & 1:
            if y >> dav & 1:                    # t4: all have accepted
                assert y >> ndac & 1, 'DAV ends before all have accepted'
                valid = False
            else:                               # t1, t9
                assert y >> nrfd & 1, 'DAV without a ready acceptor'
                assert not y >> ndac & 1, 'NDAC is still high from the last byte'
                assert t - moved >= 1.95, 'data is valid for %.2f us only' % (t - moved)
                valid = True


@cocotb.test()
async def cross_ieee488_listen(dut):
    """A talker that changes the data at once when DAV ends, a second listener on the
    bus, and a host that sleeps. The order is t10 to t14."""
    b, r = Bench(dut, await reset(dut), od=DIO), rng('listen')
    dav, nrfd, ndac = ui(0), out(0), out(1)
    b.drive(dav, 1)
    for pin in DIO:
        b.drive(pin, 1)
    await b.load(0, 'ieee488/gpib_acceptor.cham', TICK, outs=[nrfd, ndac], ins=[dav])
    await b.load(1, 'ieee488/gpib_take.cham', TICK, base=0x100, ins=DIO, in_right=False)
    await b.start(1, 0)
    await b.wait(5)
    items, got = [0, 255, 0x55, *r.randbytes(21)], []

    async def host():
        await b.wait(150)                       # the FIFO fills and holds the bus
        while True:
            got.extend(await b.get(1, 1, 1e6))
    cocotb.start_soon(host())
    start = b.us()
    for item in items:
        for k, pin in enumerate(DIO):
            b.drive(pin, 1 - (item >> k & 1))
        await b.wait(r.uniform(.3, 2))
        assert await b.until(nrfd, 1, 900) is not None, 'the listener is never ready'
        assert b.pin(ndac) == 0
        b.drive(dav, 0)
        assert await b.until(ndac, 1, 900) is not None, 'the listener does not accept'
        await b.wait(r.choice([.05, 3]))        # the other listener is slower
        b.drive(dav, 1)
        assert await b.until(ndac, 0, 9) is not None
    await b.wait(100)
    assert [w & 255 ^ 255 for w in got] == items, [hex(w) for w in got]
    order = []
    for (_, x), (t, y) in zip(b.trace, b.trace[1:]):
        for name, pin in ('DAV', dav), ('NRFD', nrfd), ('NDAC', ndac):
            if t / 1e6 >= start and (x ^ y) >> pin & 1:
                order.append(name + '+-'[1 - (y >> pin & 1)])
    order = order[order.index('DAV-'):]
    wanted = ['DAV-', 'NRFD-', 'NDAC+', 'DAV+', 'NDAC-', 'NRFD+'] * len(items)
    assert order == wanted, order[:14]
