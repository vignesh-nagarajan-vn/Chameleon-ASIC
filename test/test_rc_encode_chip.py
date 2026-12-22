"""PT2262-style remote control encoder and decoder through the Tiny Tapeout
pins (sealed list #4)."""

import cocotb

from test import reset, oracle
from blind_bench import Bench, annotations, out, rng, ui

SIGROK_ID = 'rc_encode'
TX, RX = out(0), ui(0)
SHORT = 350.0                        # us, a common setting of 433 MHz remotes
SCALE = SHORT / 8 * 15               # the decoder's tick is 1 slot
RATE = 100_000
CODE = {'0': 0b00, '1': 0b11, 'f': 0b10}


def word(code):
    """Host word of twelve tri-state bits, or of 24 plain ones."""
    if len(code) == 24:
        return sum(int(c) << k for k, c in enumerate(code))
    return sum(CODE[c] << 2 * k for k, c in enumerate(code))


async def setup(dut):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(RX, 0)
    await b.load(0, 'rc_encode/rc_encode_tx.cham', SHORT, outs=[TX])
    # Engine 1 listens to the test's sender on ui_in[0].
    await b.load(1, 'rc_encode/rc_encode_rx.cham', SHORT / 8, base=64, ins=[RX])
    await b.start(1, 0)
    return b


def decoded(b, pin, coding, start=None, flip=()):
    samples = b.samples([pin], RATE, start=start, flip=flip)
    return oracle.decode(SIGROK_ID, samples, RATE, {'data': 0},
                         {'linecoding': coding}, annotations=True)


def bits(ann):
    return ''.join(annotations(ann, 0, 1, 2, 3))


@cocotb.test(skip=oracle is None)
async def chip_rc_encode_send(dut):
    """A tri-state code and a 24-bit code queued together: four code words
    each, with the pulse widths of the datasheet."""
    r = rng('rc')
    tri = ''.join(r.choice('01f') for _ in range(9)) + '01f'
    plain = ''.join(r.choice('01') for _ in range(24))
    b = await setup(dut)
    await b.put(0, [word(tri), word(plain)])
    begin = b.us()
    await b.wait(4 * 128 * SHORT - 4000)           # in the last sync gap
    middle = b.us()
    await b.wait(4 * 128 * SHORT + 8000)
    first = oracle.decode(SIGROK_ID, b.samples([TX], RATE, end=middle), RATE,
                          {'data': 0}, annotations=True)
    assert bits(first) == tri * 4, bits(first)
    assert annotations(first, 4) == ['Sync'] * 4
    second = decoded(b, TX, 'xx1527', start=middle)
    assert bits(second) == plain * 4, bits(second)
    for level, width in b.pulses(TX, begin)[1:]:
        assert min(abs(width / SHORT - n) for n in ((1, 3) if level else (1, 3, 31, 34))) < 0.02


@cocotb.test(skip=oracle is None)
async def chip_rc_encode_receive(dut):
    """Code words of another encoder, 15% fast and 15% slow, then one with a
    bit missing and one cut off, which must not appear."""
    r = rng('rc rx')
    codes = [''.join(r.choice('01f') for _ in range(12)) for _ in range(2)]
    b = await setup(dut)

    async def send(code, unit, count=24, sync=True):
        for k in range(count):
            high = 3 if word(code) >> k & 1 else 1
            b.drive(RX, 1)
            await b.wait(high * unit)
            b.drive(RX, 0)
            await b.wait((4 - high) * unit)
        if sync:
            b.drive(RX, 1)
            await b.wait(unit)
            b.drive(RX, 0)
        await b.wait(31 * unit)

    await b.wait(31 * SHORT)
    await send(codes[0], SHORT * 0.85)
    await send(codes[0], SHORT, count=23)
    await send(codes[0], SHORT, count=10, sync=False)
    await send(codes[1], SHORT * 1.15)
    assert await b.get(1, 2) == [word(c) for c in codes]
    assert await b.rx_level(1) == 0
    ann = decoded(b, RX, 'SC52x2/HX22x2')
    assert bits(ann).startswith(codes[0]), bits(ann)


@cocotb.test(skip=oracle is None)
async def chip_rc_encode_negative(dut):
    """One pulse made long on the wire: sigrok reads f instead of 0."""
    code = '0f10f1000110'
    b = await setup(dut)
    await b.put(0, [word(code)])
    await b.wait(135 * SHORT)
    assert bits(decoded(b, TX, 'SC52x2/HX22x2')) == code
    rises = [t for t, v in b.edges(TX) if v]
    # The second pulse of the first code bit.
    fall = next(t for t, v in b.edges(TX) if not v and t > rises[1])
    bad = bits(decoded(b, TX, 'SC52x2/HX22x2', flip=[(TX, fall, fall + 2 * SHORT)]))
    assert bad == 'f' + code[1:], bad
