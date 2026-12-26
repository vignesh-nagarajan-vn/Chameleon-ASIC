"""Second test of programs/seven_segment. The programs and their first test were
not opened, only the comment blocks at their top (docs/draw/second-tests.md).

There is no standard. The font is drawn here by hand: A is the top segment, then
clockwise B, C, D (bottom), E, F, and G is the middle. The rule for a multiplexed
display is that a digit never shows the segments of its neighbor, so everything
is off while the selects change."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui

SCALE = 12
DRAWN = ['ABCDEF', 'BC', 'ABDEG', 'ABCDG', 'BCFG', 'ACDFG', 'ACDEFG', 'ABC', 'ABCDEFG', 'ABCDFG']
SEGMENTS = [bidir(k) for k in range(8)]         # the point, then A to G
SELECTS = [out(k) for k in range(4)]


def lit(value):
    """The set of lit segments for a word of `digits`."""
    return set(DRAWN[value & 15]) | ({'.'} if value >> 7 else set())


def spans(b, start):
    """[(from, to, digits selected, segments lit)] for every state of the pins."""
    rows = [(t * SCALE / 1e6, v) for t, v in b.trace]
    for (t, v), (u, _) in zip(rows, rows[1:]):
        if t >= start:
            yield t, u, [k for k, p in enumerate(SELECTS) if v >> p & 1], \
                {'.ABCDEFG'[k] for k, p in enumerate(SEGMENTS) if v >> p & 1}


@cocotb.test()
async def cross_seven_segment_display(dut):
    """All ten digits, with and without the point, changed at random moments."""
    b, r = Bench(dut, await reset(dut), scale=SCALE), rng('display')
    prog = await b.load(0, 'seven_segment/seven_segment.cham', 1, outs=SEGMENTS, in_right=False)
    await b.load(1, 'seven_segment/digit_select.cham', 1, base=0x200, outs=SELECTS)
    shown = [[r.randrange(10) | r.randrange(2) << 7] for _ in range(4)]
    await b.spi.write(prog.labels['digits'], [s[0] for s in shown])
    await b.start(0, 1)
    await b.wait(5000)
    begin, values = b.us(), [d | p << 7 for d in range(10) for p in (0, 1)]
    r.shuffle(values)
    for k, value in enumerate(values):
        await b.wait(r.uniform(1100, 1500))       # a round takes about 4 ms
        await b.spi.write(prog.labels['digits'] + k % 4, [value])
        shown[k % 4].append(value)
    await b.wait(5000)
    on, last, seen = {}, None, [[] for _ in range(4)]
    for t, u, digits, segments in spans(b, begin):
        assert len(digits) <= 1, 'two digits at %d us' % t
        if last is not None and digits != last:
            assert not segments, 'a segment is on while the selects change, at %d us' % t
        last = digits
        if segments and digits:
            assert segments in [lit(v) for v in shown[digits[0]]], (t, digits, segments)
            if not seen[digits[0]] or seen[digits[0]][-1] != segments:
                seen[digits[0]].append(segments)
            on[digits[0]] = on.get(digits[0], 0) + u - t
        assert not segments or digits, 'segments without a digit'
    for k in range(4):      # every new value came, in order
        assert seen[k][-1] == lit(shown[k][-1]), (k, seen[k][-1])
        wanted = [lit(v) for v in shown[k][1:]]
        assert seen[k][-len(wanted):] == wanted, (k, seen[k])
    assert max(on.values()) - min(on.values()) < 1200, on        # the same brightness


@cocotb.test()
async def cross_seven_segment_reader(dut):
    """The reader behind another display that blanks 15 us between its digits and
    has edges that come one after the other. The host gets the lines each time that
    they are stable again: for each digit, also for two equal ones, and after a spike."""
    b, r = Bench(dut, await reset(dut), scale=SCALE), rng('reader')
    lines = [ui(k) for k in range(4)] + [bidir(k) for k in range(4)]
    for line in lines:
        b.drive(line, 0)
    await b.load(2, 'seven_segment/segment_read.cham', 1, base=0x100, ins=lines)
    await b.start(2)
    await b.wait(200)
    while await b.rx_level(2):
        await b.get(2, 1)
    got, sent, level = [], [], 0

    async def host():
        while True:
            got.extend(await b.get(2, 1, 1e6))
    cocotb.start_soon(host())

    async def show(pattern):
        nonlocal level
        order = [k for k in range(8) if (pattern ^ level) >> k & 1]
        r.shuffle(order)
        for k in order:
            b.drive(lines[k], pattern >> k & 1)
            await b.wait(r.uniform(0, 1))
        level = pattern
    value = 0
    for _ in range(24):
        value = value if value and r.random() < .2 else r.randrange(1, 256)
        await show(value)
        sent.append(value)
        await b.wait(r.choice([300, 700]))
        if r.random() < .3:                 # a spike on one line
            await show(value ^ 1 << r.randrange(8))
            await b.wait(10)
            await show(value)
            await b.wait(200)
            sent.append(value)
        await show(0)
        await b.wait(15)
    await b.wait(3000)                      # the host needs up to 500 us for a word at this scale
    sent.append(0)                          # the display stays dark at the end
    got = [w & 0xFF for w in got]
    assert got == sent, " ".join("%02x" % x for x in got) + " for " + " ".join("%02x" % x for x in sent)
