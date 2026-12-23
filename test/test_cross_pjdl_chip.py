"""Cross test of programs/pjdl (sealed list #28) by a session that has not
read the programs or their first test. Source: the PJDL specification v5.0
(modes, tolerances, frame, synchronous response), opened as text, and the
program's README for the host words."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, rng

BUS = bidir(0)
SCALE = 5                       # faster, and the host cannot read a byte in time
MODES = {1: (44, 110, 13), 3: (28, 70, 8), 4: (26, 65, 5)}      # data, pad, latency
END, WAITS, LOST, GAVE_UP = 0x200, 0x201, 0x202, 0x203


async def bench(dut, engine, name, mode, **cfg):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(BUS, 0)                             # the pull-down
    await b.load(engine, 'pjdl/' + name, MODES[mode][0] / 16, outs=[BUS], ins=[BUS], **cfg)
    return b


class Node:
    """Another node. The pull-down is this driver at 0 while nobody sends."""

    def __init__(self, b, mode, scale=1.0, jitter=None):
        self.b = b
        self.bit, self.pad, self.latency = MODES[mode]
        self.scale, self.jitter = scale, jitter

    async def level(self, v, us):
        self.b.drive(BUS, v)
        if self.jitter:
            us += self.jitter.uniform(-1, 1)
        await self.b.wait(us * self.scale)

    async def sync(self):
        await self.level(1, self.pad)
        await self.level(0, self.bit)

    async def byte(self, value):
        await self.sync()
        await self.bits(value)

    async def bits(self, value):
        for k in range(8):
            await self.level(value >> k & 1, self.bit)
        self.b.drive(BUS, 0)

    async def frame(self, data, preamble=0):
        if preamble:                            # it runs into the first pad
            await self.level(1, preamble)
        for _ in range(3):
            await self.sync()
        for d in data:
            await self.byte(d)

    async def ask(self, polls):
        """Keep the bus busy: a high of 1/4 bit, then listen."""
        for _ in range(polls):
            await self.level(1, self.bit / 4)
            self.b.drive(BUS, 0)
            await self.b.wait(self.bit * 3 / 4)


def frames(edges, bit, pad, end):
    """Data bytes of the frames on a line, with the start time of each. Three
    pads begin a frame, a byte follows each further pad."""
    level = [(t, v) for t, v in edges]

    def at(t):
        lv = 0
        for x, v in level:
            if x > t:
                break
            lv = v
        return lv
    out_, k, count, t_next = [], 0, 0, -1
    highs = [(a, b - a) for (a, v), (b, _) in zip(level, level[1:] + [(end, 0)]) if v]
    for start, width in highs:
        fall = start + width
        if start < t_next + 2:                  # bit 7 is a 1 and runs into the pad
            start = t_next
        if fall - start < pad - 3:
            continue
        if start - t_next > bit * 2:
            out_.append([start, []])
            count = 0
        count += 1
        nine = [at(fall + (n + 0.5) * bit) for n in range(9)]
        if count > 3:
            assert nine[0] == 0
            out_[-1][1].append(sum(v << n for n, v in enumerate(nine[1:])))
            t_next = fall + 9 * bit
        else:
            t_next = fall + bit
    return out_


def queue(data, sense, preamble=0, polls=0):
    data = list(data)
    words = [sense | preamble << 16, len(data) - 1 | polls << 16]
    for k in range(0, len(data), 4):
        words.append(int.from_bytes(bytes(data[k:k + 4]), 'little'))
    return words


async def sender(dut, mode):
    r = rng('pjdl send %d' % mode)
    b = await bench(dut, 0, 'pjdl_send.cham', mode, autopull=True)
    bit, pad, latency = MODES[mode]
    sense = 40 + 9 * 16 + round(latency * 16 / bit) + 5
    await b.start(0)
    sent = [[r.choice((0, 0xFF, r.randrange(256))) for _ in range(n)] for n in (1, 4, 5, 8)]
    got = []

    async def collect():
        got.extend(await b.get(0, len(sent)))
    task = cocotb.start_soon(collect())
    for data in sent:
        await b.put(0, queue(data, sense))
    await task
    await b.wait(200)
    assert got == [0x200] * len(sent)
    line = frames(b.edges(BUS)[1:], bit, pad, b.us())
    assert [f[1] for f in line] == sent, line
    # Widths inside the tolerances: -3 +10 us in modes 3 and 4, -5 +17 in 1.
    down, up = (5, 17) if mode == 1 else (3, 10)
    for lv, w in b.pulses(BUS)[1:]:
        if lv:
            assert any(-down < w - n * bit - p < up for n in range(9) for p in (0, pad)
                       if n or p), w
    low = [w for lv, w in b.pulses(BUS)[1:] if not lv]
    assert sum(w > sense * bit / 16 - 1 for w in low) >= len(sent) - 1, 'carrier sense'


@cocotb.test()
async def cross_pjdl_send_mode4(dut):
    """Frames of 1, 4, 5 and 8 bytes on one queue, in mode 4."""
    await sender(dut, 4)


@cocotb.test()
async def cross_pjdl_send_mode3(dut):
    """The same in mode 3, which the README calls untested."""
    await sender(dut, 3)


@cocotb.test()
async def cross_pjdl_send_carrier_sense(dut):
    """Traffic of others: each high starts the wait again, also one just
    before it ends."""
    r = rng('pjdl sense')
    b = await bench(dut, 0, 'pjdl_send.cham', 4, autopull=True)
    await b.start(0)
    n = Node(b, 4)
    data = [r.randrange(256) for _ in range(3)]
    await b.put(0, queue(data, 200))
    quiet = 200 * 26 / 16
    for part in (0.3, 0.9, 0.96, 0.5):
        await n.level(1, 26)
        await n.level(0, quiet * part)
        assert not int(b.dut.uio_oe.value) & 1, part
    await n.level(1, 65)
    b.drive(BUS, 0)
    free = b.us()
    waited = await b.until(BUS, 1, 2 * quiet)
    assert waited is not None and quiet - 2 <= waited < quiet + 30, waited
    assert await b.get(0, 1) == [0x200]
    assert frames([e for e in b.edges(BUS) if e[0] > free + 1], 26, 65, b.us())[0][1] == data


@cocotb.test()
async def cross_pjdl_send_response(dut):
    """An answer after the first, a middle and the last poll, with a value
    other than 6, then none. The frame after it goes out whole."""
    r = rng('pjdl response')
    b = await bench(dut, 0, 'pjdl_send.cham', 4, autopull=True)
    await b.start(0)
    polls = 12
    for after in (1, 5, 11, None):
        data, answer = [r.randrange(256) for _ in range(2)], r.choice((6, 0, 255, r.randrange(256)))
        await b.put(0, queue(data, 200, polls=polls))
        start = b.us()
        await b.until(BUS, 1)
        await b.wait(3 * 91 + 2 * (65 + 9 * 26) - 3)
        if after is None:
            assert await b.get(0, 1) == [0x100]
            continue
        n = Node(b, 4)
        for _ in range(after):
            await b.until(BUS, 0)
            assert await b.until(BUS, 1, 40) is not None, 'no busy pulse'
        await b.until(BUS, 0)
        await b.wait(3)
        await n.sync()                          # the additional pad
        await n.byte(answer)
        assert await b.get(0, 1) == [answer], (after, answer)
        assert b.us() > start
        await b.wait(100)


async def tolerance(dut, cases):
    r = rng('pjdl tolerance')
    b = await bench(dut, 1, 'pjdl_receive.cham', 4)
    await b.start(1)
    await b.wait(400)
    for pad, nonet, preamble in cases:
        n = Node(b, 4)
        n.pad += pad
        n.bit += nonet / 9
        data = [r.choice((0, 0xFF, 0x80, r.randrange(256))) for _ in range(4)]
        got = []

        async def collect():
            got.extend(await b.get(1, 5, 6000 + preamble))
        task = cocotb.start_soon(collect())
        await n.frame(data, preamble)
        await task
        assert got == data + [END], (pad, nonet, preamble, data, [hex(g) for g in got])
        await b.wait(300)


@cocotb.test()
async def cross_pjdl_receive_tolerance(dut):
    """Frames at both ends of what the specification accepts: pad and data
    nonet from -3 to +10 us in mode 4, and a preamble of 100 pads."""
    await tolerance(dut, ((0, -2.5, 0), (9.5, 9.5, 0), (9.5, -2.5, 0),
                          (-2.5, 9.5, 0), (0, 0, 6500), (0, 0, 0)))


@cocotb.test()
async def cross_pjdl_receive_both_short(dut):
    """FV-25. Pads near the lower limit, with nonets at the nominal length and
    near the lower limit too: a sender whose clock is fast. The receiver ended
    some of the frames after one or two bytes."""
    await tolerance(dut, ((-2.5, 0, 0), (-2.5, -2.5, 0)) * 3)


@cocotb.test()
async def cross_pjdl_receive_noise(dut):
    """Things that are no frame: single pads, two pads, short highs, a high
    of a data bit. Then a good frame at once, and one that is cut inside a
    byte, and a good one again."""
    r = rng('pjdl noise')
    b = await bench(dut, 1, 'pjdl_receive.cham', 4)
    await b.start(1)
    await b.wait(400)
    n = Node(b, 4)
    for noise in ((65,), (65, 65), (26, 65), (5, 13, 26), (45, 65, 65)):
        for w in noise:
            await n.level(1, w)
            await n.level(0, 26)
        await b.wait(300)
        assert await b.rx_level(1) == 0, noise
        data = [r.randrange(256) for _ in range(2)]
        await n.frame(data)
        assert await b.get(1, 3) == data + [END], noise
        await b.wait(300)
    await n.frame([0x3C])
    await n.sync()
    await n.level(1, 26 * 3)                    # the sender dies here
    await n.level(0, 400)
    first = await b.get(1, 1)
    assert first == [0x3C]
    rest = []
    while await b.rx_level(1):
        rest += await b.get(1, 1)
    assert rest and rest[-1] in (END, LOST), rest
    data = [r.randrange(256) for _ in range(2)]
    await n.frame(data)
    assert await b.get(1, 3) == data + [END]


@cocotb.test()
async def cross_pjdl_receive_answers(dut):
    """The chip answers between two busy pulses, once, one pad and the byte,
    and the sender's next frame is received. No fight on the bus."""
    r = rng('pjdl answers')
    b = await bench(dut, 1, 'pjdl_receive.cham', 4)
    await b.start(1)
    await b.wait(400)
    for wait in (0, 7, 20):
        n = Node(b, 4)
        data, answer = [r.randrange(256) for _ in range(2)], r.choice((6, 0xFF, r.randrange(256)))
        await n.frame(data)
        polling, heard = True, []

        async def poll():
            b.drive(BUS, 0)
            while polling:
                b.drive(BUS, 1)
                await b.wait(6.5)
                b.drive(BUS, None)
                if await b.until(BUS, 1, 19.5) is None:
                    b.drive(BUS, 0)
                    b.drive(BUS, None)
                    continue
                start = b.us()
                width = await b.until(BUS, 0)
                await b.until(BUS, 1)           # the pad of the byte
                await b.until(BUS, 0)
                bits = []
                await b.wait(13)
                for _ in range(9):
                    bits.append(b.pin(BUS))
                    await b.wait(26)
                heard.append((b.us() - start, width, bits))
                b.drive(BUS, 0)
                return
        task = cocotb.start_soon(poll())
        assert await b.get(1, 3) == data + [WAITS]
        await b.wait(wait * 26)
        await b.put(1, [answer])
        for _ in range(60):
            if heard:
                break
            await b.wait(26)
        polling = False
        await task
        assert heard, wait
        _, width, bits = heard[0]
        assert -3 < width - 65 < 10, width
        assert bits == [0] + [answer >> k & 1 for k in range(8)], (answer, bits)
        await b.wait(400)
        while await b.rx_level(1):
            assert await b.get(1, 1) == [END], 'after the answer'
    assert b.fights == 0


@cocotb.test()
async def cross_pjdl_receive_fast_sender(dut):
    """FV-25 in a long frame: a clock 1.8 % fast, 16 bytes. The receiver took 182
    ticks a byte, so it fell behind a little with each one."""
    r = rng('pjdl fast')
    b = await bench(dut, 1, 'pjdl_receive.cham', 4)
    await b.start(1)
    await b.wait(400)
    data, got = [r.randrange(256) for _ in range(16)], []

    async def collect():
        got.extend(await b.get(1, len(data) + 1, 9000))
    task = cocotb.start_soon(collect())
    await Node(b, 4, scale=1 / 1.018).frame(data)
    await task
    assert got == data + [END], [hex(g) for g in got]
