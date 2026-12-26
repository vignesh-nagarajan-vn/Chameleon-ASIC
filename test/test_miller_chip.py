"""Modified Miller code of ISO/IEC 14443-2 type A through the chip pins
(public draw #15), 106 kbit/s: the chip as reader and as card. The frames are
those that start every card session: REQA and ANTICOLLISION."""

import cocotb

from test import reset
from draw_bench import DrawBench, out, ui, rng, stack, named, refused

SIGROK_ID = 'miller'
BAUD = 13.56e6 / 128
BIT = 1e6 / BAUD
RATE = 8e6
TX, RX = out(0), ui(0)


def frame(data):
    """Bits of bytes, lowest first, each with odd parity."""
    out_ = []
    for v in data:
        out_ += [v >> k & 1 for k in range(8)] + [1 ^ v.bit_count() & 1]
    return out_


REQA = [0x26 >> k & 1 for k in range(7)]            # a short frame, without parity


def words(bits):
    return [len(bits) - 1] + [sum(v << k for k, v in enumerate(bits[n:n + 32]))
                              for n in range(0, len(bits), 32)]


def check(samples, frames):
    """Bit strings with the 0 of the start and the 0 of the end."""
    ann = stack([(SIGROK_ID, {'baudrate': round(BAUD)})], samples, RATE, {'data': 0})
    got = [t.replace(' ', '') for _, t in named(SIGROK_ID, ann, 'bitstring')]
    want = ['0' + ''.join(map(str, f)) + '0' for f in frames]
    assert got == want, (got, want)


def pauses(bits):
    """Start times of the pauses in bit times, from the code rules."""
    found, last = [0], 0
    for k, v in enumerate(bits + [0], 1):
        if v:
            found.append(k + 0.5)
        elif not last:
            found.append(k)
        last = v
    return found


async def received(b, count):
    """The bits of one frame that has `count` bits with start and end."""
    got = []
    while True:
        word, = await b.get(2, 1)
        if word >> 16:
            total = ~word & 0xFFFF
            break
        got.append(word)
    bits = [v >> k & 1 for v in got[:-1] for k in range(15, -1, -1)]
    rest = total - len(bits)
    bits += [got[-1] >> k & 1 for k in range(rest - 1, -1, -1)]
    assert len(got) == total // 16 + 1 and total >= count - 1, (got, total)
    return bits[1:count - 1]


async def receiver(b, pin):
    await b.load(2, 'miller/miller_rx.cham', BIT / 32, base=0x80, ins=(pin,), in_right=False,
                 autopush=True, push_bits=16)
    await b.start(2)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_miller_reader_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('reader')
    await b.load(1, 'miller/miller_tx.cham', BIT / 16, outs=(TX,), autopull=True)
    await b.start(1)
    frames = [REQA, frame([0x93, 0x20]), frame([0x93, 0x70] + [r.randrange(256)
                                                             for _ in range(3)])]
    cocotb.start_soon(b.put(1, sum(map(words, frames), [])))
    await b.wait(BIT * (sum(len(f) + 8 for f in frames) + 5))
    samples = b.samples((TX,), RATE)
    check(samples, frames)
    # The standard: pauses of 2 to 3 us, at the right place in the bit.
    falls = [t for t, v in b.edges(TX) if not v]
    widths = [w for level, w in b.pulses(TX) if not level]
    assert all(2.0 < w <= 3.0 for w in widths), widths
    for f in frames:
        want = pauses(f)
        got = [(t - falls[0]) / BIT for t in falls[:len(want)]]
        assert all(abs(x - y) < 0.04 for x, y in zip(got, want)), (got, want)
        falls = falls[len(want):]
    assert not falls
    wrong = [REQA, frames[1][:4] + [1 - frames[1][4]] + frames[1][5:], frames[2]]
    dut._log.info(refused(check, samples, wrong))
    second = [t for t, v in b.edges(TX) if not v][len(pauses(REQA)) + 3]
    dut._log.info(refused(check, b.samples((TX,), RATE, flip=[(TX, second - 0.1, second + 3.1)]),
                          frames))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_miller_card(dut):
    """A bench reader with pauses of 2 to 3 us and 0.4 us of jitter."""
    b, r = DrawBench(dut, await reset(dut)), rng('card')
    b.drive(RX, 1)
    await receiver(b, RX)
    frames = [REQA, frame([0x93, 0x20]), frame([r.randrange(256) for _ in range(5)])]
    await b.wait(20)
    for f in frames:
        task = cocotb.start_soon(received(b, len(f) + 2))
        at = 0.0
        for p in pauses(f):
            start = p * BIT + r.uniform(-0.4, 0.4) * (p > 0)
            await b.wait(start - at)
            width = r.uniform(2.0, 3.0)
            b.drive(RX, 0)
            await b.wait(width)
            b.drive(RX, 1)
            at = start + width
        await b.wait(BIT * 5)
        got = await task
        assert got == f, (got, f)
    check(b.samples((RX,), RATE), frames)
