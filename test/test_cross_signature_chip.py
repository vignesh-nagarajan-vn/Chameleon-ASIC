"""Second test of programs/signature. The programs and their first test were not
opened, only the comment blocks at their top (docs/draw/second-tests.md).

Source: HP Application Note 222-2, page 4: Start and Stop open and close the
window, "data is input to the Signal Analyzer and processed every clock cycle
within a Start/Stop interval", data is stable at the active clock edge. The
register has 16 bits with feedback from 7, 9, 12 and 16."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui
from chameleon import host

DATA, START, STOP, CLOCK = (ui(k) for k in range(4))


def signature(data):
    q = [0] * 17                        # q[1] is the newest
    for bit in data:
        q = [0, bit ^ q[7] ^ q[9] ^ q[12] ^ q[16]] + q[1:16]
    return sum(q[k] << k - 1 for k in range(1, 17))


def windows(rows):
    """The data of each window. `rows` lists (START, STOP, DATA) at each clock."""
    found, was, stopped, window = [], 1, 1, None
    for start, stop, data in rows:
        if window is None:
            if start and not was:
                window = [data]
        elif stop and not stopped:
            found.append(window)
            window = None
        else:
            window.append(data)
        was, stopped = start, stop
    return found


def pattern(r, length, before=2):
    """Rows with one window of `length` clocks. START and STOP are pulses or stay."""
    rows = [(0, 0, r.randrange(2)) for _ in range(before)]
    wide = r.randrange(1, length + 1)
    rows += [(int(k < wide), 0, r.randrange(2)) for k in range(length)]
    return rows + [(0, 1, r.randrange(2))] * r.randrange(1, 3)


async def analyser(b, *more):
    await b.load(1, 'signature/sig_analyser.cham', 1 / 15, base=0x100, ins=[DATA, START, STOP, CLOCK], in_right=False)
    await b.start(1, *more)            # before host(), which uses the SPI too
    got = []

    async def host():
        while True:
            got.extend(await b.get(1, 1, 1e6))
    cocotb.start_soon(host())
    return got


@cocotb.test()
async def cross_signature_analyse(dut):
    """Windows of 1 to 300 clocks at 1 MHz, duty cycles of 30 to 70 %, a clock that pauses."""
    b, r = Bench(dut, await reset(dut)), rng('analyse')
    for pin in DATA, START, STOP, CLOCK:
        b.drive(pin, 0)
    got = await analyser(b)
    await b.wait(3)
    rows = []
    for length in (300, 1, 2, 16, 17, 3, 100, 50, 20):
        rows += pattern(r, length, before=2 if length > 10 else 25)      # the host needs time
    rows += [(0, 0, 1)] * 4 + [(1, 0, 1)] * 20 + [(1, 1, 1)] + [(0, 0, 0)] * 3
    high = .5
    for n, (start, stop, data) in enumerate(rows):
        if n % 40 == 0:                     # never two falling edges closer than 1 us
            await b.wait(.4)
            high = r.uniform(.3, .7)
        b.drive(CLOCK, 1)
        for pin, level in (START, start), (STOP, stop), (DATA, data):
            b.drive(pin, level)
        await b.wait(high)
        b.drive(CLOCK, 0)
        await b.wait(1 - high)
        if r.random() < .02:
            await b.wait(r.uniform(0, 9))
    await b.wait(60)
    wanted = [signature(w) for w in windows(rows)]
    assert len(wanted) == 10 and [w & 0xFFFF for w in got] == wanted, ([hex(w) for w in got], [hex(w) for w in wanted])


@cocotb.test()
async def cross_signature_one_wire(dut):
    """FV-79. In recordings of an HP instrument START and STOP are the same wire,
    the highest address line. One rise opens the gate and the next one closes it.
    The program took the level of STOP and closed after one clock. There the
    levels change soon after the falling edge of CLOCK, so the pins have filters."""
    b, r = Bench(dut, await reset(dut)), rng('one wire')
    for pin in DATA, START, STOP, CLOCK:
        b.drive(pin, 0)
    await b.spi.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(k): 8 for k in range(3)})[0]])
    got = await analyser(b)
    await b.wait(3)
    rows = [(0, 0, 1)] * 2
    for high, low in ((20, 30), (40, 1), (1, 40), (33, 33), (1, 1), (25, 25), (60, 9), (9, 60)):
        rows += [(1, 1, r.randrange(2)) for _ in range(high)]
        rows += [(0, 0, r.randrange(2)) for _ in range(low)]
    rows += [(1, 0, 1)] * 5 + [(0, 1, 0)] * 9 + [(0, 0, 1)] * 7 + [(0, 1, 1)] * 2     # two wires that overlap
    rows += [(0, 0, 0)] * 2 + [(1, 1, 1)] * 4 + [(1, 0, 0)] * 3 + [(1, 1, 0)] + [(0, 0, 0)] * 3
    for start, stop, data in rows:
        await b.wait(.02)
        b.drive(DATA, data)
        await b.wait(.08)
        b.drive(START, start)
        b.drive(STOP, stop)
        await b.wait(.4)
        b.drive(CLOCK, 1)
        await b.wait(.5)
        b.drive(CLOCK, 0)
    await b.wait(60)
    wanted = [signature(w) for w in windows(rows)]
    assert len(wanted) > 5 and [w & 0xFFFF for w in got] == wanted, ([hex(w) for w in got], [hex(w) for w in wanted])


@cocotb.test()
async def cross_signature_source(dut):
    """The pattern source: levels change with the rising edge only, one clock for
    each byte, none in a pause of the host. The analyser on the same wires agrees."""
    b, r = Bench(dut, await reset(dut)), rng('source')
    pins = [out(1), out(2), out(3), out(0)]             # START STOP CLOCK DATA
    await b.load(0, 'signature/sig_stimulus.cham', 2 / 15, outs=pins)    # 0.94 MHz, for the analyser
    wires = {out(1): START, out(2): STOP, out(3): CLOCK, out(0): DATA}
    for pin in wires.values():
        b.drive(pin, 0)

    async def wire():
        while True:
            for source, pin in wires.items():
                b.drive(pin, b.pin(source))
            await b.changed.wait()
    cocotb.start_soon(wire())
    got = await analyser(b, 0)
    await b.wait(3)
    start, rows = b.us(), []
    for length in 37, 5, 90:
        rows += pattern(r, length, before=25)
    rows += [(0, 0, 0)] * (-len(rows) % 4)
    for k in range(0, len(rows), 4):
        await b.put(0, [sum((a | s << 1 | d << 3) << 8 * i for i, (a, s, d) in enumerate(rows[k:k + 4]))])
        if r.random() < .3:
            await b.wait(r.uniform(0, 20))
    await b.wait(40)
    trace = [(t / 1e6, v) for t, v in b.trace if t / 1e6 >= start]
    seen, mask = [], 1 << out(1) | 1 << out(2) | 1 << out(0)
    for (_, x), (t, y) in zip(trace, trace[1:]):
        rise, fall = ~x & y & 1 << out(3), x & ~y & 1 << out(3)
        assert not (x ^ y) & mask or rise, 'a level changes at %.2f us without the rising edge' % t
        if fall:
            seen.append((y >> out(1) & 1, y >> out(2) & 1, y >> out(0) & 1))
    assert seen == rows, (len(seen), len(rows))
    wanted = [signature(w) for w in windows(rows)]
    assert [w & 0xFFFF for w in got] == wanted, (got, wanted)
