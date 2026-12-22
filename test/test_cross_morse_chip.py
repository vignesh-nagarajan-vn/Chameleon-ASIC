"""Cross test of programs/morse (sealed list #5), written without reading the
program or its first test.

Source: Recommendation ITU-R M.1677-1 (10/2009), opened: the signals of Part I
section 1.1 and the lengths of section 2 (dash 3, inside a letter 1, between
letters 3, between words 7). The host words are those of the README."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

UNIT = 60000                   # us, 20 words per minute
SCALE = 15000
CODE = {}
for line in """a .- b -... c -.-. d -.. e . f ..-. g --. h .... i .. j .--- k -.- l .-..
m -- n -. o --- p .--. q --.- r .-. s ... t - u ..- v ...- w .-- x -..- y -.-- z --..
1 .---- 2 ..--- 3 ...-- 4 ....- 5 ..... 6 -.... 7 --... 8 ---.. 9 ----. 0 -----
. .-.-.- , --..-- : ---... ? ..--.. ' .----. - -....- / -..-. ( -.--. ) -.--.-
" .-..-. = -...- + .-.-. @ .--.-.""".splitlines():
    part = line.split()
    CODE.update(zip(part[::2], part[1::2]))


def widths(text):
    """[(level, units)] of a text, by section 2 of the Recommendation."""
    seq = []
    for w, group in enumerate(text.lower().split(' ')):
        if w:
            seq.append((0, 7))
        for k, char in enumerate(group):
            if k:
                seq.append((0, 3))
            for n, sign in enumerate(CODE[char]):
                if n:
                    seq.append((0, 1))
                seq.append((1, 3 if sign == '-' else 1))
    return seq


def raw(signs):
    return 0x8000 | 1 << len(signs) | sum((c == '-') << k for k, c in enumerate(signs))


async def key(b, seq, stretch=lambda: 1.0, unit=UNIT):
    for level, n in seq:
        b.drive(ui(0), level)
        await b.wait(n * unit * stretch())
    b.drive(ui(0), 0)


async def sender(dut):
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'morse/morse_tx.cham', UNIT / 24, outs=[out(0)])
    await b.start(0)
    return b


async def receiver(dut, scale=SCALE):
    b = Bench(dut, await reset(dut), scale=scale)
    b.drive(ui(0), 0)
    await b.load(0, 'morse/morse_rx.cham', UNIT / 24, ins=[ui(0)])
    await b.start(0)
    await b.wait(8 * UNIT)
    while await b.rx_level(0):                 # a space before the first signal
        assert await b.get(0, 1) == [0x20]
    return b


def check(b, text):
    got = b.pulses(out(0))
    got = got[1:] if got and got[0][0] == 0 else got
    want = widths(text)
    assert len(got) == len(want), (len(got), len(want))
    for k, ((lv, us), (level, n)) in enumerate(zip(got, want)):
        assert lv == level and abs(us / UNIT - n) < 0.1, (text, k, lv, us / UNIT, n)


@cocotb.test()
async def cross_morse_tx_lengths(dut):
    """Every length of section 2, for the marks at the edges of the table."""
    b = await sender(dut)
    text = 'E T 5 0 "H-0/0" (@)'
    await b.put(0, [ord(c) for c in text])
    await b.wait(80 * UNIT)
    check(b, text)


@cocotb.test()
async def cross_morse_tx_character_without_signal(dut):
    """'%' has no signal (section 3.3). The letters around it stay whole and
    apart: at least the space between letters."""
    b = await sender(dut)
    await b.put(0, [ord(c) for c in 'a%n'])
    await b.wait(25 * UNIT)
    got = b.pulses(out(0))
    got = got[1:] if got[0][0] == 0 else got
    units = [round(us / UNIT) for _, us in got]
    assert units[:3] == [1, 1, 3] and units[4:] == [3, 1, 1], units
    assert units[3] >= 3, units


@cocotb.test()
async def cross_morse_tx_after_a_pause(dut):
    """A letter that comes late starts whole."""
    b = await sender(dut)
    await b.put(0, [ord('r')])
    await b.wait(20 * UNIT)
    begin = b.us()
    await b.put(0, [ord('k')])
    await b.wait(20 * UNIT)
    got = [(lv, round(us / UNIT)) for lv, us in b.pulses(out(0), begin)][1:]
    assert got == widths('k'), got


@cocotb.test()
async def cross_morse_rx_uneven_hand(dut):
    """Each length up to 15 % off, and the whole at 90 % and 110 %."""
    # Slower than the other tests: one host read takes 25 us of simulation, and
    # E and the two spaces around it must not wait in the FIFO.
    b, r = await receiver(dut, 5000), rng('cross morse')
    for unit in (0.9 * UNIT, 1.1 * UNIT):
        text = ''.join(r.choice(sorted(CODE)) for _ in range(5)) + ' e t'
        task = cocotb.start_soon(key(b, widths(text), lambda: r.uniform(.85, 1.15), unit))
        got = await b.get(0, len(text), 400 * UNIT)
        await task
        assert got == [ord(c) for c in text.upper()], (
            '%s read as %s' % (text, ''.join(chr(w & 127) for w in got)),
            [(lv, round(us / UNIT, 2)) for lv, us in b.pulses(ui(0))[-12:]])
        await b.wait(10 * UNIT)
        got = await b.get(0, await b.rx_level(0))
        assert got in ([], [0x20]), got         # the end of the last word, once


@cocotb.test()
async def cross_morse_rx_signals_and_recovery(dut):
    """Signs without a character (section 1.1.3), a signal that is too long,
    a key held down, and a good letter after each."""
    b = await receiver(dut)

    async def letter():
        while True:                             # a pause of the test is a space
            got = await b.get(0, 1, 100 * UNIT)
            if got != [0x20]:
                return got

    async def play(signs, dash=3):
        seq = []
        for c in signs:
            seq += [(1, dash if c == '-' else 1), (0, 1)]
        await key(b, seq[:-1] + [(0, 3)])

    for signs, word in (('........', raw('........')), ('...-.-', raw('...-.-')),
                        ('.-' * 7, raw('.-' * 7)), ('.' * 15, 0x8000), ('..-..', None),
                        ('--.', ord('G')), ('-.-', ord('K'))):
        task = cocotb.start_soon(play(signs))
        got = await letter()
        await task
        assert word is None or got == [word], (signs, [hex(w) for w in got])
    await play('-', dash=60)
    await letter()
    task = cocotb.start_soon(play('.--.'))
    got = await letter()
    await task
    assert got == [ord('P')], got
