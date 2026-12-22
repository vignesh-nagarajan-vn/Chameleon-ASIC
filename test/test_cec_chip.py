"""HDMI-CEC initiator and follower through the Tiny Tapeout pins (sealed list
#2). Both engines share one open-drain bus with a device played here."""

import cocotb

from test import reset, oracle
from blind_bench import Bench, annotations, bidir, rng

SIGROK_ID = 'cec'
TX, RX = bidir(0), bidir(1)          # one wire
SCALE = 250
RATE = 100_000
OWN = 4                              # the follower's logical address


def words(frame):
    """Initiator host words of a frame, header first."""
    to_all = frame[0] & 15 == 15
    return [v << 8 | (k == len(frame) - 1) << 7 | to_all << 6 for k, v in enumerate(frame)]


def blocks(frame):
    """Follower RX words of a frame."""
    return [(k == 0) << 9 | v << 1 | (k == len(frame) - 1) for k, v in enumerate(frame)]


class Device:
    """Another CEC device: sends frames with its own timing (ms)."""

    def __init__(self, b, start=(3.7, 4.5), one=0.6, zero=1.5, period=2.4):
        self.b, self.start, self.low, self.period = b, start, (zero, one), period

    async def pulse(self, low, total):
        self.b.drive(TX, 0)
        await self.b.wait(low * 1000)
        self.b.drive(TX, None)
        await self.b.wait((total - low) * 1000)

    async def bit(self, v):
        await self.pulse(self.low[v], self.period)

    async def send(self, frame, bits=None):
        """Send a frame, or only its first `bits` bits. Returns the
        acknowledge levels."""
        levels = []
        await self.pulse(*self.start)
        for k, value in enumerate(frame):
            for v in [value >> n & 1 for n in range(7, -1, -1)] + [k == len(frame) - 1]:
                if bits == 0:
                    return levels
                bits = None if bits is None else bits - 1
                await self.bit(int(v))
            self.b.drive(TX, 0)
            await self.b.wait(self.low[1] * 1000)
            self.b.drive(TX, None)
            await self.b.wait(1050 - self.low[1] * 1000)
            levels.append(self.b.pin(TX))
            await self.b.wait(self.period * 1000 - 1050)
        return levels


async def setup(dut):
    b = Bench(dut, await reset(dut), scale=SCALE, od=[TX, RX], ties=[(TX, RX)])
    await b.load(0, 'cec/cec_tx.cham', 150, outs=[TX], ins=[TX], od=[TX],
                 out_right=0, pull_bits=16)
    await b.load(1, 'cec/cec_rx.cham', 50, base=64, outs=[RX], ins=[RX], od=[RX],
                 in_right=0)
    await b.start(1, 0)
    await b.put(1, [OWN])
    await b.wait(500)
    return b


def decoded(b, flip=()):
    return oracle.decode(SIGROK_ID, b.samples([TX], RATE, flip=flip), RATE,
                         {'cec': 0}, annotations=True)


def text(frame):
    return ':'.join('%02x' % v for v in frame)


@cocotb.test(skip=oracle is None)
async def chip_cec_initiator(dut):
    """Queued frames: to the follower, to an absent device, to all."""
    r = rng('cec tx')
    mine = [0x04, 0x44, r.randrange(256)]
    absent = [0x05, r.randrange(256)]
    everyone = [0x0F, 0x36]
    b = await setup(dut)
    cocotb.start_soon(b.put(0, words(mine) + words(absent) + words(everyone)))
    seen = await b.get(1, 5, timeout=1e6)
    status = await b.get(0, 3, timeout=1e6)
    await b.wait(12_000)
    assert seen == blocks(mine) + blocks(everyone), [hex(w) for w in seen]
    assert status == [0, 1, 0], status
    ann = decoded(b)
    assert annotations(ann, 7) == [text(mine), text(absent[:1]), text(everyone)]
    ends = [t.rsplit(' ', 1)[1] for t in annotations(ann, 8)]
    assert ends == ['ACK', 'NACK', 'ACK'], ends
    assert annotations(ann, 9) == [], annotations(ann, 9)
    # At least 7 bit periods between frames of one initiator.
    highs = [w for level, w in b.pulses(TX) if level and w > 5000]
    assert len(highs) >= 2 and min(highs) >= 7 * 2400, highs


@cocotb.test(skip=oracle is None)
async def chip_cec_follower(dut):
    """Frames of another device at the limits of its timing: to the follower,
    to somebody else, to all, and one cut off by a new start bit."""
    r = rng('cec rx')
    a, c, e = ([0x04, r.randrange(256)], [0x0F, r.randrange(256)], [0x34, r.randrange(256)])
    b = await setup(dut)
    fast = Device(b, start=(3.5, 4.3), one=0.4, zero=1.3, period=2.05)
    slow = Device(b, start=(3.9, 4.7), one=0.8, zero=1.7, period=2.75)
    got = cocotb.start_soon(b.get(1, 6, timeout=1e6))
    assert await fast.send(a) == [0, 0]
    await b.wait(8000)
    assert await slow.send([0x05]) == [1]
    await b.wait(8000)
    assert await slow.send(c) == [1, 1]
    await b.wait(8000)
    await fast.send([0x04], bits=5)
    assert await slow.send(e) == [0, 0]
    await b.wait(12_000)
    assert await got == blocks(a) + blocks(c) + blocks(e)
    ann = decoded(b)
    frames = annotations(ann, 7)
    assert [f for f in frames if ':' in f] == [text(a), text(c), text(e)], frames


@cocotb.test(skip=oracle is None)
async def chip_cec_arbitration(dut):
    """Two initiators start together. The lower address wins, the chip stops
    sending, reports it, and its next frame goes through."""
    b = await setup(dut)
    await b.put(0, words([0x84]))
    await b.until(TX, 0, 60_000)
    assert await Device(b).send([0x04, 0x82]) == [0, 0]
    assert await b.get(0, 1) == [2]
    assert await b.get(1, 2) == blocks([0x04, 0x82])
    await b.put(0, words([0x84]))
    assert await b.get(0, 1) == [0]
    await b.wait(12_000)
    assert annotations(decoded(b), 7) == ['04:82', '84']


@cocotb.test(skip=oracle is None)
async def chip_cec_negative(dut):
    """The sigrok check fails when one data bit has the wrong length."""
    b = await setup(dut)
    await b.put(0, words([0x04, 0x44]))
    await b.get(0, 1, timeout=1e6)
    await b.wait(12_000)
    falls = [t for t, v in b.edges(TX) if not v]
    # Falling edge 0 is the start bit, 1 to 10 the header block.
    t = falls[12]                                   # second data bit, a 1
    rise = next(u for u, v in b.edges(TX) if v and u > t)
    assert annotations(decoded(b), 7) == ['04:44']
    assert annotations(decoded(b, [(TX, rise, t + 1500)]), 7) == ['04:04']
