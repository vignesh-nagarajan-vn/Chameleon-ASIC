"""A 7-segment display through the chip pins (public draw #5). The chip drives
four multiplexed digits from a table that the host changes, and reads the
segment lines of another display."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, out, ui, rng, stack, texts, refused

SIGROK_ID = 'seven_segment'
SEGMENTS = tuple(bidir(k) for k in range(8))              # A to G, point
SELECT = tuple(out(k) for k in range(4))
CHANNELS = {name: k for k, name in enumerate(['a', 'b', 'c', 'd', 'e', 'f', 'g', 'dp'])}
# Lit segments, from the usual drawing of the digits: A top, clockwise, G middle.
LIT = {'0': 'ABCDEF', '1': 'BC', '2': 'ABDEG', '3': 'ABCDG', '4': 'BCFG', '5': 'ACDFG',
       '6': 'ACDEFG', '7': 'ABC', '8': 'ABCDEFG', '9': 'ABCDFG', 'A': 'ABCEFG', 'b': 'CDEFG',
       'C': 'ADEF', 'd': 'BCDEG', 'E': 'ADEFG', 'F': 'AEFG'}
DIGITS = '0123456789AbCdEF'


def check(samples, rate, want):
    """The digits in time order, without the blank time between them."""
    ann = stack([(SIGROK_ID, {'show_unknown': 'yes'})], samples, rate, CHANNELS)
    got = [t for t in texts(ann) if t.strip()]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_seven_segment_and_negative(dut):
    """All 16 characters on 4 digits, 1 ms each, and the digit selects."""
    b, r = DrawBench(dut, await reset(dut), scale=12), rng('display')
    show = await b.load(1, 'seven_segment/seven_segment.cham', 1.0,
                        outs=(SEGMENTS[7],) + SEGMENTS[:7], in_right=False)
    await b.load(2, 'seven_segment/digit_select.cham', 1.0, base=0x40, outs=SELECT)
    order = list(range(16))
    r.shuffle(order)
    rounds = [[(v, r.random() < 0.4) for v in order[k:k + 4]] for k in range(0, 16, 4)]
    want = []

    async def text(chars):
        await b.spi.write(show.labels['digits'], [v | p << 7 for v, p in chars])
    await text(rounds[0])
    await b.start(2, 1)
    for k, chars in enumerate(rounds):
        await b.until(SELECT[3], 1)
        if k < 3:
            await b.wait(100)                 # digit 4 is loaded, the next is digit 1
            await text(rounds[k + 1])
        await b.until(SELECT[3], 0)
        want += [DIGITS[v] + '.' * p for v, p in chars]
    samples = b.samples(SEGMENTS, 1e6)
    check(samples, 1e6, want)
    assert all(DIGITS[v] in LIT for v in order)
    # One digit select is on while segments are lit, in turn, 1 kHz.
    lit, seen = None, []
    for word in b.samples(SEGMENTS + SELECT, 1e6):
        segments, select = word & 0xFF, word >> 8
        if segments and segments != lit:
            assert select in (1, 2, 4, 8), select
            seen.append(select)
        lit = segments
    assert seen == [1, 2, 4, 8] * 4, seen
    ons = [t for t, v in b.edges(SELECT[0]) if v]           # the first is the start
    assert all(abs(y - x - 4000) < 40 for x, y in zip(ons[1:], ons[2:])), ons
    # The negative control: segment G stuck for one digit, and a wrong text.
    a = [t for t, v in b.edges(SELECT[1]) if v][1]
    dut._log.info(refused(check, b.samples(SEGMENTS, 1e6, flip=[(SEGMENTS[6], a + 50, a + 900)]),
                          1e6, want))
    dut._log.info(refused(check, samples, 1e6, want[1:] + want[:1]))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_segment_read(dut):
    """Another display, whose segments change one after the other within
    10 us. The host turns the lines into digits."""
    b, r = DrawBench(dut, await reset(dut)), rng('read')
    names = {frozenset(v): k for k, v in LIT.items()}
    word = [r.choice(DIGITS) for _ in range(6)]
    word = [c for k, c in enumerate(word) if not k or word[k - 1] != c]
    for pin in SEGMENTS:
        b.drive(pin, 0)
    await b.load(1, 'seven_segment/segment_read.cham', 1.0, ins=SEGMENTS)
    await b.start(1)
    task = cocotb.start_soon(b.get(1, len(word) + 1))
    await b.wait(60)
    for c in word:
        for k in r.sample(range(7), 7):
            b.drive(SEGMENTS[k], int('ABCDEFG'[k] in LIT[c]))
            await b.wait(r.random() * 1.5)
        await b.wait(80)
    for pin in SEGMENTS:
        b.drive(pin, 0)
    got = [frozenset('ABCDEFG'[k] for k in range(7) if v >> k & 1) for v in await task]
    assert not got[0] and [names[g] for g in got[1:]] == word, (got, word)
    dut._log.info('read %s' % ''.join(word))
