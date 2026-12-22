"""Qi power receiver packets, both directions, through the Tiny Tapeout pins
(sealed list #3)."""

from functools import reduce

import cocotb

from test import reset, oracle
from blind_bench import Bench, annotations, bidir, rng, ui

SIGROK_ID = 'qi'
TX, RX = bidir(0), ui(0)
SCALE = 46.875                       # the receiver's tick is 2 slots
RATE = 200_000


def packet(*data):
    """Message with its checksum: the XOR of header and message."""
    return list(data) + [reduce(lambda a, b: a ^ b, data)]


def char(v):
    parity = 1 ^ bin(v).count('1') & 1
    return v << 1 | parity << 9 | 1 << 10


def words(data):
    return [char(v) | (k == len(data) - 1) << 11 for k, v in enumerate(data)]


def received(data):
    return [char(v) >> 1 for v in data] + [0x400]


async def send(b, pin, data, bit=500.0, r=None, ones=11):
    """Another sender: bit time and jitter of its own, idle level kept."""
    level = b.pin(pin)
    line = [1] * ones + [char(v) >> k & 1 for v in data for k in range(11)]
    for v in line:
        for part in ([bit / 2, bit / 2] if v else [bit]):
            level ^= 1
            b.drive(pin, level)
            await b.wait(part + (r.uniform(-12, 12) if r else 0))
    b.drive(pin, level ^ 1)


async def setup(dut, source):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(RX, 0)
    await b.load(0, 'qi/qi_tx.cham', 25, outs=[TX], ins=[TX])
    await b.load(1, 'qi/qi_rx.cham', 6.25, base=64, ins=[source])
    await b.start(1, 0)
    return b


def decoded(b, pin, flip=()):
    return oracle.decode(SIGROK_ID, b.samples([pin], RATE, flip=flip), RATE, {'qi': 0},
                         annotations=True)


@cocotb.test(skip=oracle is None)
async def chip_qi_send(dut):
    """Two queued packets from engine 0. sigrok and engine 1 read them."""
    r = rng('qi')
    strength, error = r.randrange(256), r.randrange(1, 100)
    one, two = packet(0x01, strength), packet(0x03, error)
    b = await setup(dut, TX)
    cocotb.start_soon(b.put(0, words(one) + words(two)))
    assert await b.get(1, 8, 6e4) == received(one) + received(two)
    ann = decoded(b, TX)
    assert annotations(ann, 5) == ['Signal Strength: %d' % strength,
                                   'Control Error: %d' % error]
    assert annotations(ann, 4) == ['%02x' % v for v in one + two]
    assert annotations(ann, 6) == ['Checksum OK'] * 2
    assert annotations(ann, 1) == []
    gap = max(w for _, w in b.pulses(TX)[1:])
    assert gap >= 7000, gap


@cocotb.test(skip=oracle is None)
async def chip_qi_receive(dut):
    """Packets of another sender, 4% fast and 4% slow, with jitter, one with
    the opposite idle level, and one cut off in the middle."""
    r = rng('qi rx')
    one, two = packet(0x01, r.randrange(256)), packet(0x05, r.randrange(101))
    b = await setup(dut, RX)
    await b.wait(1000)
    got = cocotb.start_soon(b.get(1, 4, 6e4))
    await send(b, RX, one, 480, r)
    await b.wait(2000)
    await send(b, RX, [0x01])                    # cut off after the header
    await b.wait(2000)
    assert await got == received(one)
    assert await b.get(1, 2, 1e4) == received([0x01])
    b.drive(RX, b.pin(RX) ^ 1)
    await b.wait(2000)
    got = cocotb.start_soon(b.get(1, 4, 6e4))
    await send(b, RX, two, 520, r, ones=25)
    assert await got == received(two)
    ann = decoded(b, RX)
    assert annotations(ann, 5) == ['Signal Strength: %d' % one[1],
                                   'Charge Status: %d' % two[1]]


@cocotb.test(skip=oracle is None)
async def chip_qi_negative(dut):
    """One data bit changed on the wire: sigrok reads another value and
    reports the parity and the checksum."""
    b = await setup(dut, TX)
    cocotb.start_soon(b.put(0, words(packet(0x01, 0x55))))
    await b.get(1, 4, 6e4)
    ann = decoded(b, TX)
    assert annotations(ann, 5) == ['Signal Strength: 85']
    assert annotations(ann, 6) == ['Checksum OK']
    # Bit 1 of the value, a 0: 15 ones, one byte, the start bit and bit 0.
    first = b.edges(TX)[1][0]
    t = first + (15 + 11 + 1 + 1) * 500
    bad = decoded(b, TX, [(TX, t + 250, 1e9)])
    assert annotations(bad, 5) == ['Signal Strength: 87'], annotations(bad, 5)
    assert 'Parity error' in annotations(bad, 1)
    assert annotations(bad, 6) == ['Checksum error']
