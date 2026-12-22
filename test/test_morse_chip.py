"""Morse code sender and receiver through the Tiny Tapeout pins (sealed list
#5, ITU-R M.1677-1).

The sender runs on engine 0 (uo_out[0]), the receiver on engine 1 (ui_in[0]).
The receiver's input comes from the keyer in this file, never from the chip.
The time unit is 108 clocks (1.8 us), 33 333 times faster than 60 ms (20
words per minute); the sample rate given to sigrok is scaled to match."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'morse'
FOLDER = os.path.join(ROOT, 'programs', 'morse')
DIV = 0x120
UNIT = 24 * 4 * DIV / 256           # clocks per time unit of the sender
NOMINAL = 0.06                      # seconds per unit, 20 words per minute
RATE = UNIT / NOMINAL               # clock rate as sigrok sees it
STEP = 4                            # clocks per sample

# ITU-R M.1677-1, part I, section 1.
SIGNS = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ', (
    '.- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. '
    '... - ..- ...- .-- -..- -.-- --..').split()))
SIGNS.update(zip('1234567890', (
    '.---- ..--- ...-- ....- ..... -.... --... ---.. ----. -----').split()))
SIGNS.update({'.': '.-.-.-', ',': '--..--', ':': '---...', '?': '..--..',
              "'": '.----.', '-': '-....-', '/': '-..-.', '(': '-.--.',
              ')': '-.--.-', '"': '.-..-.', '=': '-...-', '+': '.-.-.',
              '@': '.--.-.'})
SIGROK = {"'": '\u2019', '"': '\u201c \u201d'}    # how sigrok prints two of them


def raw(signal):
    """Host word of a signal without an ASCII character."""
    return 0x8000 | sum((c == '-') << k for k, c in enumerate(signal)) | 1 << len(signal)


def schedule(items):
    """[(level, units)] for a list of signal strings, ' ' for a word space."""
    out = []
    for s in items:
        if s == ' ':
            out[-1] = (0, 7)
            continue
        for c in s:
            out += [(1, 3 if c == '-' else 1), (0, 1)]
        out[-1] = (0, 3)
    return out


def signals(text):
    return [' ' if c == ' ' else SIGNS[c.upper()] for c in text]


async def load(spi, engine, name, base, div=DIV, new=True):
    prog = asm.assemble_file(os.path.join(FOLDER, name), base=base)[0]
    if new:
        await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(engine, host.CFG0),
                    host.cfg_words(prog.config(), div))
    await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])


async def record(dut, samples):
    while True:
        await ClockCycles(dut.clk, STEP, rising=False)
        samples.append(int(dut.uo_out.value) & 1)


async def feed(dut, spi, words, items):
    """One write frame that streams words into the TX FIFO. The FIFO holds
    two words, so word k goes out only after word k - 2 has left it."""
    spi._pin(7, 0)
    await ClockCycles(dut.clk, 6)
    await send_bytes(dut, spi, host.write_frame(host.engine_addr(0, host.TX_FIFO), []))
    now, start, popped = 0, None, []
    for k, w in enumerate(words):
        if k >= 2:
            while now < popped[k - 2] + UNIT / 2:
                await ClockCycles(dut.clk, 8)
                now += 8
        now += await send_bytes(dut, spi, host.write_frame(0, [w])[3:])
        if start is None:
            start = now
        units = 4 if items[k] == ' ' else sum(u for _, u in schedule([items[k]]))
        popped.append((popped[-1] + last if popped else start))
        last = units * UNIT
    await ClockCycles(dut.clk, 6)
    spi._pin(7, 1)
    await ClockCycles(dut.clk, 12)
    return popped[-1] + last - now


async def send_bytes(dut, spi, data):
    for byte in data:
        for k in range(8):
            spi._pin(5, (byte >> (7 - k)) & 1)
            await ClockCycles(dut.clk, 6)
            spi._pin(6, 1)
            await ClockCycles(dut.clk, 6)
            spi._pin(6, 0)
    return 96 * len(data)


def check_timing(samples, items):
    """Every signal and every space has its length from section 2."""
    runs, last = [], 0
    for k in range(1, len(samples)):
        if samples[k] != samples[k - 1]:
            runs.append((samples[k - 1], (k - last) * STEP / UNIT))
            last = k
    want = schedule(items)
    got = runs[1:]                       # after the idle time before the text
    assert len(got) == len(want) - 1, (len(got), len(want))
    for (level, units), (gl, gu) in zip(want, got):
        assert level == gl and abs(units - gu) < 0.06, (level, units, gl, gu)


def words_of(samples):
    out = oracle.decode(SIGROK_ID, samples, RATE / STEP, {'data': 0},
                        {'timeunit': NOMINAL}, annotations=True)
    assert not any(d[0] == 1 and '!!' in d[1][0] for _, _, d in out), 'bad length'
    return [d[1][0] for _, _, d in out if d[0] == 4]


async def drain(dut, spi, engine, got):
    while True:
        level = ((await spi.read(host.engine_addr(engine, host.FIFO_STATUS)))[0] >> 2) & 3
        if level:
            got += await spi.read(host.engine_addr(engine, host.RX_FIFO), level)


async def key(dut, spi, items, unit, rng):
    """An independent keyer with uneven hands: every length is up to 20 %
    off."""
    for level, units in schedule(items):
        spi._pin(0, level)
        await ClockCycles(dut.clk, round(unit * units * rng.uniform(0.8, 1.2)))
    spi._pin(0, 0)


@cocotb.test(skip=oracle is None)
async def chip_morse_send(dut):
    """All letters, figures and punctuation marks, in random order and words, without a gap
    between the characters; then two signs given as signal codes."""
    rng = random.Random(1677)
    spi = await reset(dut)
    await load(spi, 0, 'morse_tx.cham', 0)
    chars = list(SIGNS)
    rng.shuffle(chars)
    text = ''
    while chars:
        n = rng.randint(3, 9)
        text += ''.join(chars[:n]) + ' '
        chars = chars[n:]
    text = 'EE e' + text.lower()         # the shortest signals back to back
    items = signals(text) + ['...-.', '.-...']   # understood, wait
    codes = [ord(c) for c in text] + [raw(s) for s in items[len(text):]]
    samples = []
    recorder = cocotb.start_soon(record(dut, samples))
    left = await feed(dut, spi, codes, items)
    await ClockCycles(dut.clk, int(left + 8 * UNIT))
    recorder.cancel()
    assert (await spi.read(host.global_addr(host.G_HOST_STATUS)))[0] == 0, 'TX_DROP'
    check_timing(samples, items)
    want = [''.join(SIGROK.get(c, c) for c in w).lower() for w in text.split()]
    assert words_of(samples) == want + ['UNDERSTOODWAIT']


@cocotb.test()
async def chip_morse_receive(dut):
    """Uneven keying, two seeds; signs with and without an ASCII character,
    a code that is no sign, and too many elements. The text with the short
    signs is slower, because each sign is one word for the host to read."""
    spi = await reset(dut)
    await spi.write(host.xbar_in_addr(1), [host.input_selects([host.in_pin_ui(0)])])
    for seed, div, text in ((1, 0x280, 'AT E?'),
                            (2, 0x140, '@Q.8+CX/ZWY-4(5)=J,L\'0:V3KF7')):
        await load(spi, 1, 'morse_rx.cham', 0x100, div, seed == 1)
        got = []
        reader = cocotb.start_soon(drain(dut, spi, 1, got))
        extra = [' ', '...-.', '..-..', '........', ' ', '-' * 14, '.' * 15, 'E']
        items = signals(text) + (extra[:-1] + [SIGNS['E']] if seed == 1 else [])
        unit = 96 * div / 256
        await key(dut, spi, items, unit, random.Random(seed))
        await ClockCycles(dut.clk, int(6 * unit) + 3000)
        reader.cancel()
        spi._pin(7, 1)
        spi._pin(6, 0)
        await ClockCycles(dut.clk, 12)
        want = [ord(c) for c in text]
        if seed == 1:
            want += [32, raw('...-.'), raw('..-..'), raw('........'), 32,
                     raw('-' * 14), 0x8000, ord('E')]
        want += [32]
        assert got == want, [(k, hex(g), hex(w))
                             for k, (g, w) in enumerate(zip(got, want)) if g != w][:3]
        assert (await spi.read(host.global_addr(host.G_IRQ_STATUS)))[0] >> 8 == 0


@cocotb.test(skip=oracle is None)
async def chip_morse_negative(dut):
    """A dot stretched to a dash changes the sign, a signal of two units is
    reported as a wrong length, and an unknown character raises the
    interrupt and leaves the line alone."""
    spi = await reset(dut)
    await load(spi, 0, 'morse_tx.cham', 0)
    samples = []
    recorder = cocotb.start_soon(record(dut, samples))
    await spi.write(host.engine_addr(0, host.TX_FIFO), [ord('%')])
    await ClockCycles(dut.clk, 600)
    assert not any(samples), 'sent a character that has no signal'
    assert (await spi.read(host.global_addr(host.G_IRQ_STATUS)))[0] & 1
    assert (await spi.read(host.engine_addr(0, host.DEBUG0 + 7)))[0] >> 8 & 0xFF == 1
    left = await feed(dut, spi, [ord('S'), ord('O')], signals('SO'))
    await ClockCycles(dut.clk, int(left + 8 * UNIT))
    recorder.cancel()
    check_timing(samples, signals('SO'))
    assert words_of(samples) == ['so']
    unit = round(UNIT / STEP)
    end = next(k for k in range(1, len(samples)) if samples[k - 1] and not samples[k])
    dash = samples[:end] + [1] * (2 * unit) + samples[end:]
    assert words_of(dash) == ['do']
    for bad, error in ((dash, (AssertionError,)),
                       (samples[:end] + [1] * unit + samples[end:], (AssertionError,))):
        try:
            check_timing(bad, signals('SO'))
        except error:
            continue
        raise RuntimeError('a wrong length passed the timing check')
    try:
        words_of(samples[:end] + [1] * unit + samples[end:])
    except AssertionError:
        return
    raise RuntimeError('sigrok did not report a signal of two units')
