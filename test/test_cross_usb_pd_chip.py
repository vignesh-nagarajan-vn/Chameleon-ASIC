"""Cross test of programs/usb_power_delivery (sealed list #34) by a session
that has not read the program or its first test. Source: general knowledge of
the USB Power Delivery physical layer (BMC at 270 to 330 kbit/s, 64 preamble
bits starting with 0, 4b5b, ordered sets, CRC-32, 25 us between frames,
GoodCRC within 195 us, no GoodCRC for a GoodCRC). The specification was not
opened. Registers and host words from the README."""

import zlib

import cocotb

from test import reset
from blind_bench import Bench, bidir, rng

from chameleon import host

CC = bidir(0)
BIT = 1e6 / 300e3
SCALE = 4
FOUR = (0b11110, 0b01001, 0b10100, 0b10101, 0b01010, 0b01011, 0b01110, 0b01111,
        0b10010, 0b10011, 0b10110, 0b10111, 0b11010, 0b11011, 0b11100, 0b11101)
S1, S2, S3, R1, R2, EOP = 0b11000, 0b10001, 0b00110, 0b00111, 0b11001, 0b01101
CODE = {17: S1, 18: S2, 19: S3, 20: R1, 21: R2}
SOP, SOP1, SOP2 = (17, 17, 17, 18), (17, 17, 19, 19), (17, 19, 17, 19)
HARD = (20, 20, 20, 21)
BUFFER = 0x340


def ordered(codes):
    return sum(c << 12 + 5 * k for k, c in enumerate(codes))


def message(kind, objects=(), number=0, bits=0x0):
    """Header and data objects as bytes. `bits`: roles and revision."""
    head = kind | bits | number << 9 | len(objects) << 12
    return head.to_bytes(2, 'little') + b''.join(o.to_bytes(4, 'little') for o in objects)


def symbols(sop, payload=None, eop=True, crc_xor=0):
    out_ = [CODE[c] for c in sop]
    if payload is not None:
        crc = zlib.crc32(payload) ^ crc_xor
        for d in payload + crc.to_bytes(4, 'little'):
            out_ += [FOUR[d & 15], FOUR[d >> 4]]
        if eop:
            out_.append(EOP)
    return out_


def frame_bits(syms, preamble=64):
    return [k & 1 for k in range(preamble)] + [s >> k & 1 for s in syms for k in range(5)]


class Partner:
    def __init__(self, b, rate=1.0, jitter=None):
        self.b, self.bit, self.jitter = b, BIT / rate, jitter

    async def send(self, bits, tail=True, first=0):
        """BMC: an edge at each bit start, one more in the middle of a 1. An
        edge ends the last bit. If it goes up, the line stays high for one more
        bit. Then it is held low for 1 us or more (USB PD R3.0, 5.8.1). The
        first edge comes `first` us early."""
        b, level = self.b, 0
        if first:
            b.drive(CC, 1)
            await b.wait(first)
        for v in bits:
            for half in (0, 1):
                if half == 0 or v:
                    level ^= 1
                    b.drive(CC, level)
                w = self.bit / 2
                await b.wait(w + (self.jitter.uniform(-.1, .1) if self.jitter else 0))
        self.last_bit = b.us()
        if level:
            b.drive(CC, 0)
            await b.wait(2)
        elif tail:
            b.drive(CC, 1)                      # the edge that ends the last bit
            await b.wait(self.bit)
            b.drive(CC, 0)
            await b.wait(2)
        b.drive(CC, None)
        self.end = b.us()

    async def message(self, payload, sop=SOP, first=0, **kw):
        await self.send(frame_bits(symbols(sop, payload, **kw)), first=first)


def packets(b, start):
    """[(start, end of the last bit, ordered set codes, payload)] that the
    chip sent, from the time its output was on."""
    sent, on = [], None
    for t, v, oe in b.oe:
        if t < start:
            continue
        if oe and on is None:
            on, edges, level = t, [], None
        if on is not None and v != level and oe:
            edges.append(t)
            level = v
        if not oe and on is not None:
            sent.append((on, t, edges, level))
            on = None
    out_ = []
    for a, z, edges, level in sent:
        assert level == 0, 'the line ends low'
        times = edges
        bits, k = [], 0
        if edges[1] - edges[0] < 0.3 * BIT or edges[0] == a and edges[1] - edges[0] > 1.2 * BIT:
            edges = edges[1:]                   # driven low before the first bit
        while k + 1 < len(edges):
            gap = edges[k + 1] - edges[k]
            if gap < 0.75 * BIT:
                if k + 2 >= len(edges):
                    break
                assert abs(edges[k + 2] - edges[k] - BIT) < 0.1 * BIT, edges[k + 2] - edges[k]
                bits.append(1)
                k += 2
            else:
                assert abs(gap - BIT) < 0.1 * BIT, gap
                bits.append(0)
                k += 1
        assert bits[:64] == [n & 1 for n in range(64)], bits[:70]
        # An edge up at the end of the last bit: high for one more bit.
        end = edges[k - 1] if len(bits) % 5 == 0 else edges[k]
        if len(bits) % 5 == 0:
            assert bits.pop() == 0
        assert len(bits) % 5 == 4, 'a frame of %d bits' % len(bits)
        assert end in (times[-1], times[-2]), 'edges after the end of the frame'
        if end == times[-2]:
            assert abs(times[-1] - end - BIT) < 0.1 * BIT, \
                'high for %.2f us after the last bit' % (times[-1] - end)
        assert z - times[-1] >= 1 and z - end <= 23, 'tHoldLowBMC, tEndDriveBMC'
        syms = [sum(v << n for n, v in enumerate(bits[n:n + 5])) for n in range(64, len(bits), 5)]
        codes = tuple({v: n for n, v in CODE.items()}[s] for s in syms[:4])
        body = None
        if len(syms) > 4:
            nib = [FOUR.index(s) for s in syms[4:syms.index(EOP)]]
            data = bytes(x | y << 4 for x, y in zip(nib[::2], nib[1::2]))
            assert zlib.crc32(data[:-4]) == int.from_bytes(data[-4:], 'little')
            body = data[:-4]
        out_.append((a, end, codes, body))
    return out_


async def port(dut, scale=SCALE):
    b = Bench(dut, await reset(dut), scale=scale)
    b.drive(CC, None)
    prog = await b.load(0, 'usb_power_delivery/usb_pd.cham', scale / 15)
    spi = b.spi
    await spi.write(prog.labels['gap'], [340 // scale])
    await spi.write(host.xbar_bidir_addr(0), [host.route(host.src_lane(0), host.src_lane(0))])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane0_p=host.in_pin_uio(0))])
    for lane, regs in ((0, [(host.L_DIV, round(100 / scale * 256)),
                            (host.L_CTRL, host.lane_ctrl(idle_bits=2)),
                            (host.L_SYNC, host.lane_sync(0x4444, 16))]),
                       (1, [(host.L_DIV, 4 * 256), (host.L_CTRL, host.lane_ctrl(32)),
                            (host.L_SYNC, host.lane_sync(0, 1))] + host.lane_crc_preset(
                                'a', 32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF, 0xC704DD7B))):
        for r, v in regs:
            await spi.write(host.lane_addr(lane, r), [v])
    await spi.write(0x3C0, [0xDEADBEEF] * 32)       # the buffers, X in simulation
    b.oe = []

    async def watch():
        while True:
            on = int(dut.uio_oe.value) & 1
            b.oe.append((b.us(), int(dut.uio_out.value) & 1, on))
            await cocotb.triggers.First(cocotb.triggers.ValueChange(dut.uio_oe),
                                        cocotb.triggers.ValueChange(dut.uio_out))
    cocotb.start_soon(watch())
    await b.start(0)
    await b.wait(100)
    b.prog = prog
    return b


def split(word):
    return word & 0x3FF, word >> 10 & 3, word >> 12


async def stored(b, address, payload):
    """The bytes of a message in the chip's memory. Engine memory is only
    readable while an engine is stopped; engines 1 to 3 are."""
    n = (len(payload) - 2) // 4
    words = await b.spi.read(address, n + 1)
    return (words[0] & 0xFFFF).to_bytes(2, 'little') + b''.join(
        w.to_bytes(4, 'little') for w in words[1:])


@cocotb.test()
async def cross_usb_pd_receive(dut):
    """Messages of 0, 1 and 7 objects from partners 10 % off, each with its
    GoodCRC in time and with the right number."""
    r = rng('pd receive')
    b = await port(dut)
    for k, (rate, n) in enumerate(((1.0, 0), (0.9, 1), (1.1, 7), (0.95, 2), (1.05, 0))):
        p = Partner(b, rate, r if k == 3 else None)
        objects = [r.choice((0, 0xFFFFFFFF, r.randrange(1 << 32))) for _ in range(n)]
        body = message(r.randrange(2, 16) if n == 0 else r.randrange(1, 4), objects, k + 3)
        start = b.us()
        await p.message(body)
        address, status, kind = split((await b.get(0, 1))[0])
        assert status == 0 and kind == ordered(SOP) >> 12, (rate, n, status)
        assert await stored(b, address, body) == body, (rate, n)
        await b.wait(600)
        sent = packets(b, start)
        assert len(sent) == 1, len(sent)
        a, _, codes, answer = sent[0]
        assert codes == SOP and len(answer) == 2
        head = int.from_bytes(answer, 'little')
        assert head & 31 == 1 and head >> 12 == 0 and head >> 9 & 7 == k + 3, hex(head)
        assert 25 <= a - p.end <= 195, a - p.end


@cocotb.test()
async def cross_usb_pd_no_answer(dut):
    """Nothing is sent after a GoodCRC, SOP', SOP'', a wrong CRC, a missing
    EOP, a hard reset, or a message for a set with two symbols wrong. A
    receiver may take SOP with one wrong symbol, and the README says that this
    one does."""
    r = rng('pd silent')
    b = await port(dut)
    p = Partner(b)
    body = message(3, (), 2)
    cases = [('goodcrc', symbols(SOP, message(1, (), 5)), 0),
             ("sop'", symbols(SOP1, body), 0), ("sop''", symbols(SOP2, body), 0),
             ('crc', symbols(SOP, body, crc_xor=1 << r.randrange(32)), 2),
             ('eop', symbols(SOP, body, eop=False), 2),
             ('hard reset', symbols(HARD), 1)]
    for name, syms, want in cases:
        start = b.us()
        await p.send(frame_bits(syms))
        _, status, _ = split((await b.get(0, 1, 3000))[0])
        assert status == want, (name, status)
        await b.wait(400)
        assert packets(b, start) == [], name
    for places, answered in (((0,), True), ((1,), True), ((3,), True), ((0, 2), False)):
        syms = symbols(SOP, body)
        for k in places:
            syms[k] = 0b00000
        start = b.us()
        await p.send(frame_bits(syms))
        await b.wait(600)
        assert bool(packets(b, start)) == answered, places
        while await b.rx_level(0):
            await b.get(0, 1)


@cocotb.test()
async def cross_usb_pd_send(dut):
    """Three messages and a hard reset on one queue: 25 us or more between
    them. A message that is due while the partner talks waits for the end."""
    r = rng('pd send')
    b = await port(dut)
    sent, address = [], BUFFER
    start = b.us()
    for n in (0, 7, 1):
        body = message(4 if n == 0 else 1, [r.randrange(1 << 32) for _ in range(n)], n)
        words = [int.from_bytes(body[:2], 'little')] + [
            int.from_bytes(body[k:k + 4], 'little') for k in range(2, len(body), 4)]
        await b.spi.write(address, words)
        sent.append((SOP, body, address))
        address += 8
    await b.put(0, [ordered(s) | a for s, _, a in sent] + [ordered(HARD)])
    await b.wait(4500)
    got = packets(b, start)
    assert [(c, m) for _, _, c, m in got] == [(s, m) for s, m, _ in sent] + [(HARD, None)]
    for x, y in zip(got, got[1:]):
        assert y[0] - x[1] >= 25, y[0] - x[1]
    # Busy line: the request comes in the middle of the partner's message.
    p = Partner(b)
    start = b.us()
    task = cocotb.start_soon(p.message(message(1, (), 1)))
    await b.wait(150)
    await b.put(0, [ordered(SOP) | BUFFER])
    await task
    await b.wait(1200)
    got = packets(b, start)
    assert [m for _, _, _, m in got] == [sent[0][1]], got
    assert got[0][0] - p.end >= 25, 'inter-frame gap'
    assert b.fights == 0


@cocotb.test()
async def cross_usb_pd_after_noise(dut):
    """A preamble that stops and messages cut at several places, then a good
    one after 150 us. The sender of a cut message has no GoodCRC and waits
    longer than that, tReceive, before it tries again."""
    r = rng('pd noise')
    b = await port(dut)
    p = Partner(b)
    body = message(1, [r.randrange(1 << 32)], 6)
    whole = frame_bits(symbols(SOP, body))
    for name, bits in (('preamble', whole[:40]), ('sop', whole[:78]), ('header', whole[:95]),
                       ('object', whole[:141]), ('crc', whole[:-12])):
        await p.send(bits)
        await b.wait(150)
        start = b.us()
        await p.send(whole)
        await b.wait(700)
        words = []
        while await b.rx_level(0):
            words += await b.get(0, 1)
        assert words and split(words[-1])[1] == 0, (name, [hex(w) for w in words])
        assert all(split(w)[1] == 2 for w in words[:-1]), name
        assert len(packets(b, start)) == 1, name


@cocotb.test()
async def cross_usb_pd_gap_after_own_packet(dut):
    """The partner begins 25 us after the chip's last bit, tInterFrameGap. At
    the real rate, because the program's own time does not scale."""
    b = await port(dut, scale=1)
    p = Partner(b)
    for n in range(2):
        start = b.us()
        await b.put(0, [ordered(HARD)])
        while not b.oe[-1][2]:
            await b.wait(5)
        while b.oe[-1][2]:
            await b.wait(0.1)
        last = packets(b, start)[-1][1]
        await b.wait(last + 25 - b.us())
        await p.message(message(3, (), n))
        assert split((await b.get(0, 1, 2000))[0])[1] == 0, n
        await b.wait(500)


@cocotb.test()
async def cross_usb_pd_gap_after_goodcrc(dut):
    """FV-24. The partner sends GoodCRC and 25 us later, which is allowed, its
    next message. The chip needed 26.7 us of quiet and did not see it. At the
    real rate, because the program's own time does not scale."""
    b = await port(dut, scale=1)
    p = Partner(b)
    for n in range(2):
        await p.message(message(1, (), n))
        await b.wait(p.last_bit + 25 - b.us())
        await p.message(message(3, (), n))
        words = await b.get(0, 2, 2000)
        assert [split(w)[1] for w in words] == [0, 0], n
        await b.wait(500)


@cocotb.test()
async def cross_usb_pd_end_of_frame(dut):
    """FV-60. USB PD R3.0, 5.8.1: an edge ends the last bit of a frame. If it
    goes up, the line stays high for one more bit, then low for 1 us or more,
    and is released within 23 us. `packets` checks this. A message ends with an
    edge up when its frame has an odd number of ones."""
    r = rng('pd end')
    b = await port(dut)
    for edge_up in (True, False, True):
        while True:
            body = message(4, (), r.randrange(8), r.randrange(8) << 5)
            if sum(frame_bits(symbols(SOP, body))) % 2 == edge_up:
                break
        await b.spi.write(BUFFER, [int.from_bytes(body, 'little')])
        start = b.us()
        await b.put(0, [ordered(SOP) | BUFFER])
        await b.wait(900)
        (_, end, codes, sent), = packets(b, start)
        assert (codes, sent) == (SOP, body)
        assert (b.edges(CC, start)[-1][0] > end) == edge_up


@cocotb.test()
async def cross_usb_pd_long_first_bit(dut):
    """FV-76. In recordings of real ports the first half bit of a packet is up to
    0.7 us longer than the others, more than a quarter period of the lane. The
    lane took the first edge and ignored all later ones. It then sampled close
    to an edge, and lost the packet when the clocks drifted over it. The rates
    here let that happen after the preamble."""
    r = rng('pd first')
    b = await port(dut, scale=1)
    for n, (rate, first) in enumerate(((.9993, .6), (.9996, .7), (.98, .6), (1.02, .7), (.9999, .8))):
        p = Partner(b, rate)
        body = message(1, [r.randrange(1 << 32)], n)
        await p.message(body, first=first)
        address, status, _ = split((await b.get(0, 1, 2000))[0])
        assert status == 0, (rate, first)
        assert await stored(b, address, body) == body
        await b.wait(800)
