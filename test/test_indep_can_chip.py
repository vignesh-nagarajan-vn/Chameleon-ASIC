# SPDX-License-Identifier: Apache-2.0
"""Independent tests of the CAN node (programs/can), written from ISO 11898-1
and the README without seeing the firmware or its first tests. The bus
partner is indep_can.py. docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, CLOCK_PS, Pads, SCALE, SHORT, cases, host, load, now_ps, pop, program,
                   reset, sampled, seeded, spawn, start)
from indep_can import ACK, Frame, Node, encode, judge

try:
    from chameleon import oracle  # needs pysigrok; without it that check is left out
except ImportError:
    oracle = None

TX, RX = 0, 1                 # engines; the lanes have the same numbers
RXD, TXD, ACKPIN = 0, 1, 2    # uio
MBIT = 60 * CLOCK_PS          # 1 Mbit/s in chip clocks

# Data that needs many stuff bits, or none.
NASTY = [0x00, 0xFF, 0x0F, 0xF0, 0x78, 0x87, 0x83, 0x7C, 0xE0, 0x1F, 0x55, 0xAA, 0xC1, 0x3E]


class Can:
    """The chip on the bus as a node, with a host that empties it."""

    def __init__(self, dut, spi, pads):
        self.dut, self.spi, self.pads = dut, spi, pads
        self.got = []         # frames delivered
        self.status = []      # words of the sender
        self.busy = False

    async def poll(self):
        """Read every frame that is waiting."""
        for addr in await pop(self.spi, RX):
            assert addr & 0xFFFF in (0x3F0, 0x3F4, 0x3F8, 0x3FC), hex(addr)
            words = await self.spi.read(addr & 0xFFFF, 4)
            ident, ext, rtr, dlc, data = host.can_rx_frame(words)
            self.got.append(Frame(ident, int(ext), int(rtr), dlc, bytes(data)))

    async def send(self, f):
        addr, words, go = host.can_node_tx_words(
            f.ident, f.data, bool(f.ext), bool(f.rtr), f.dlc)
        await self.spi.write(addr, words)
        await self.spi.write(host.engine_addr(TX, host.TX_FIFO), [go])


def transceiver(pads, delay):
    """TXD to the bus and the bus to RXD, each `delay` ns late. The chip
    compares TXD with RXD, so the two must be separate nets."""
    async def later(net, level):
        if delay:
            await Timer(delay, 'ns')
        pads.set(net, 'transceiver', level)

    def saw(net, level):
        if net == 'txd':
            spawn(later('bus', level))
        elif net == 'bus':
            spawn(later('rxd', level))
    pads.watch.append(saw)


async def setup(dut, bit_clocks=60, node=False, filter_clocks=0, delay=50):
    spi = await reset(dut)
    pads = Pads(dut, {'bus': [], 'txd': [TXD, ACKPIN], 'rxd': [RXD]})
    transceiver(pads, delay)
    pin = host.in_pin_uio
    rx = program('can/can_rx.cham')
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=pin(RXD))])
    if filter_clocks:
        fui, fuio = host.filter_words({pin(RXD): filter_clocks})
        await spi.write(host.X_FILTER_UI, [fui, fuio])
    await spi.write(host.xbar_in_addr(RX), [host.input_selects([pin(RXD)])])
    ack = host.src_engine(RX, 0)
    await spi.write(host.xbar_bidir_addr(ACKPIN), [host.route(ack, ack, open_drain=True)])
    for r, v in host.can_rx_lane_regs(bit_clocks):
        await spi.write(host.lane_addr(1, r), [v])
    await load(spi, RX, rx, host.can_rx_div(bit_clocks))
    # The host reads 4 words of every frame and a short frame fills fewer. The
    # SRAM model gives X for a word that was never written.
    await spi.write(0x3F0, [0] * 16)
    if node:
        tx = program('can/can_node_tx.cham', rx.base + len(rx.words))
        await spi.write(host.xbar_in_addr(TX), [host.input_selects([pin(RXD), pin(TXD)])])
        for r, v in host.can_node_tx_lane_regs(bit_clocks):
            await spi.write(host.lane_addr(0, r), [v])
        await spi.write(host.xbar_bidir_addr(TXD), [host.route(
            host.src_lane(0), host.src_engine(TX, 0), open_drain=True)])
        await load(spi, TX, tx, host.can_rx_div(bit_clocks))
        await start(spi, TX)
    await start(spi, RX)
    spawn(pads.run())
    await Timer(20 * bit_clocks * CLOCK_PS, 'ps')
    assert pads.level['bus'] == 1, 'the chip holds an idle bus'
    return Can(dut, spi, pads)


def random_frame(rng, ext=None, most=8):
    ext = rng.randrange(2) if ext is None else ext
    width = 29 if ext else 11
    ident = rng.choice([rng.getrandbits(width), rng.getrandbits(width), 0,
                        (1 << width) - 1, rng.getrandbits(width) & rng.getrandbits(width)])
    rtr = int(rng.random() < 0.2)
    dlc = rng.randrange(0, most + 1) if rng.random() < 0.8 or most < 8 else rng.randrange(9, 16)
    n = 0 if rtr else min(dlc, 8)
    pick = rng.randrange(3)
    data = bytes(rng.randrange(256) if pick else rng.choice(NASTY) for _ in range(n))
    return Frame(ident, ext, rtr, dlc, data)


def plain(f, **k):
    return [b for b, _ in encode(f, **k)]


async def play(pads, bits, T, who='gen'):
    """Drive levels at a fixed bit time. Returns the bus level at 50% and at
    87.5% of every bit: the span of sample points real controllers use."""
    t = now_ps()
    seen = []
    for i, b in enumerate(bits):
        pads.set('bus', who, b)
        levels = []
        for part in (0.5, 0.875, 1.0):
            await Timer(max(1, round(t + (i + part) * T - now_ps())), 'ps')
            levels.append(pads.level['bus'])
        seen.append(tuple(levels[:2]))
    pads.set('bus', who, 1)
    return seen


async def check_stream(can, streams, T=MBIT, start_low=None):
    """Play bit streams, compare every bus level and every delivered frame
    with the judge. streams: [(label, bits)]."""
    todo = []
    done = []

    async def reader():
        while not done:
            await can.poll()
    r = cocotb.start_soon(reader())
    for label, bits in streams:
        seen = await play(can.pads, bits, T)
        todo.append((label, bits, seen))
    await Timer(round(20 * T), 'ps')
    done.append(1)
    await r
    await can.poll()
    want, count, bad = [], 0, []
    for label, bits, seen in todo:
        acks, frames, _ = judge(bits)
        count += len(frames)
        want += [(label, f) for f in frames]
        for i, (b, s) in enumerate(zip(bits, seen)):
            e = 0 if i in acks else b
            if s != (e, e):
                bad.append('%s: bit %d is %s, expected %d%s' % (
                    label, i, s, e, ' (ACK slot)' if i in acks else ''))
    got = can.got[:]
    can.got.clear()
    if got != [f for _, f in want]:
        for k, (label, f) in enumerate(want):
            if k >= len(got) or got[k] != f:
                bad.append('%s: delivery %d should be %s, is %s' % (
                    label, k, f, got[k] if k < len(got) else None))
                break
        else:
            bad.append('delivered too much: %s' % (got[len(want):],))
    assert not bad, '%d problems: %s' % (len(bad), '\n'.join(bad[:12]))
    return count


@cocotb.test(skip=GATES)
async def chip_indep_can_rx_random(dut):
    """Random frames of every kind, with reserved bits both ways."""
    rng = seeded(dut, 'can_rx_random')
    can = await setup(dut)
    streams = []
    for k in range(cases(40)):
        f = random_frame(rng)
        opt = dict(r0=rng.randrange(2), r1=rng.randrange(2), srr=int(rng.random() < 0.8))
        bits = plain(f, **opt)
        streams.append(('%d %s %s' % (k, f, opt),
                        [1] * rng.randrange(2, 5) + [1] * max(0, 90 - len(bits)) + bits))
    n = await check_stream(can, streams)
    dut._log.info('%d frames', n)


# A receiver sees a frame that stops as a stuff error at the sixth recessive
# bit. A passive error flag of 6 bits, 8 bits of delimiter and the intermission
# follow before the next frame, so such a frame needs a longer gap.
CUT = 12


def good(rng):
    """A short frame that must get through after whatever came before it."""
    return random_frame(rng, most=1)


def damaged(rng, bits, at, mode):
    """`bits` with position `at` inverted. mode 'on': the rest follows
    unchanged. 'flag': another node's error flag follows some bits later.
    'cut': the sender stops there."""
    out = bits[:at] + [1 - bits[at]]
    if mode == 'on':
        out += bits[at + 1:]
    elif mode == 'flag':
        out += bits[at + 1:at + 1 + rng.randrange(0, 7)] + [0] * rng.randrange(6, 13)
    return out


@cocotb.test(skip=GATES)
async def chip_indep_can_rx_flips(dut):
    """One wrong bit at every position of a frame, each followed by a good
    frame after the shortest gap. The judge decides what must be taken."""
    rng = seeded(dut, 'can_rx_flips')
    can = await setup(dut)
    total = taken = 0
    for _ in range(max(1, round(SCALE))):
        f = random_frame(rng, most=2 if SCALE <= 1 else 8)
        n = len(plain(f))
        # A tenth of the positions by default; all of them from scale 10 up.
        where = list(range(n))
        if SCALE < 10:
            where = sorted(rng.sample(where, cases(24)))
        streams = []
        for at in where:
            mode = rng.choice(['on', 'on', 'flag', 'cut'])
            g = good(rng)
            bad = damaged(rng, plain(f), at, mode)
            streams.append(('%s flip %d of %d %s, then %s' % (f, at, n, mode, g),
                            [1] * rng.randrange(20, 40) + bad
                            + [1] * (rng.randrange(11, 14) + CUT * (mode == 'cut'))
                            + plain(g) + [1] * 11))
            total += 1
        taken += await check_stream(can, streams)
    dut._log.info('%d damaged frames, %d frames delivered', total, taken)


@cocotb.test(skip=GATES)
async def chip_indep_can_rx_tail(dut):
    """A dominant bit, or a flag of 6 or 12, at every place from the CRC
    delimiter to the third bit of intermission."""
    rng = seeded(dut, 'can_rx_tail')
    can = await setup(dut)
    streams = []
    n = 0
    for _ in range(max(1, round(SCALE))):
        for at in range(13):
            if SCALE < 1 and rng.random() > SCALE:
                continue
            for length in ([rng.choice([1, 6, 12])] if SCALE <= 1 else [1, 2, 6, 12]):
                f, g = random_frame(rng, most=1), good(rng)
                bits = plain(f) + [1] * 3
                p = len(bits) - 13 + at
                bits = bits[:p] + [0] * length + bits[p + length:]
                streams.append(('%s tail bit %d, %d dominant, then %s' % (f, at, length, g),
                                [1] * 40 + bits + [1] * (10 + CUT * (at == 12 and length < 6))
                                + plain(g) + [1] * 11))
                n += 1
    taken = await check_stream(can, streams)
    dut._log.info('%d frame tails, %d frames delivered', n, taken)


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_can_rx_noise(dut):
    """Frames with several wrong bits, pieces of frames and random levels."""
    rng = seeded(dut, 'can_rx_noise')
    can = await setup(dut)
    streams = []
    for k in range(cases(25)):
        bits = plain(random_frame(rng, most=8 if SCALE > 1 else 3))
        kind = rng.randrange(4)
        if kind == 0:
            for _ in range(rng.randrange(2, 6)):
                bits[rng.randrange(len(bits))] ^= 1
        elif kind == 1:
            bits = bits[rng.randrange(len(bits)):]
        elif kind == 2:
            at = rng.randrange(1, len(bits))
            n = rng.randrange(1, 20)
            bits[at:at + n] = [rng.randrange(2)] * n
        else:
            bits = [int(rng.random() < 0.6) for _ in range(rng.randrange(10, 60))]
        streams.append(('%d kind %d' % (k, kind), [1] * 30 + bits
                        + [1] * (CUT + rng.randrange(10, 14)) + plain(good(rng)) + [1] * 11))
    n = await check_stream(can, streams)
    dut._log.info('%d disturbances, %d frames delivered', len(streams), n)


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_can_rx_clock(dut):
    """Sender clocks up to 1% off (the README's figure), long frames with
    worst-case data, a random phase before every frame."""
    rng = seeded(dut, 'can_rx_clock')
    can = await setup(dut)
    n = 0
    for k in range(cases(20)):
        ppm = rng.choice([-10000, 10000, rng.randrange(-10000, 10001)])
        d = rng.choice([[0xFF] * 8, [0] * 8, [0x55] * 8, [0x0F] * 8,
                        [rng.randrange(256) for _ in range(8)]])
        f = Frame(rng.getrandbits(29), 1, 0, 8, bytes(d))
        await Timer(rng.randrange(1, 60 * CLOCK_PS), 'ps')
        n += await check_stream(can, [('%s at %d ppm' % (f, ppm), [1] * 11 + plain(f))],
                                T=MBIT * (1 + ppm * 1e-6))
    dut._log.info('%d frames', n)


@cocotb.test(skip=GATES, expect_fail=True)     # FV-03
async def chip_indep_can_rx_glitch(dut):
    """Short dominant pulses on an idle bus: no frame, no ACK, and the next
    frame is still received."""
    rng = seeded(dut, 'can_rx_glitch')
    can = await setup(dut)
    pads, bad, n = can.pads, [], max(8, cases(25))
    for k in range(n):
        width = rng.randrange(20, 400)            # ns; a bit is sampled at 50%
        gap = rng.uniform(0.5, 14)                # bits to the next frame
        await Timer(round(20 * MBIT), 'ps')
        pads.set('bus', 'glitch', 0)
        await Timer(width, 'ns')
        pads.set('bus', 'glitch', 1)
        await Timer(round(gap * MBIT), 'ps')
        f = good(rng)
        try:
            await check_stream(can, [(
                'glitch %d ns, %.2f bits before %s' % (width, gap, f), plain(f))])
        except AssertionError as e:
            bad.append(str(e))
            can.got.clear()
    dut._log.info('%d glitches, %d frames lost', n, len(bad))
    assert not bad, '%d of %d: %s' % (len(bad), n, '\n'.join(bad[:8]))


async def settle(can, done, bits=3000):
    """Poll the host side until done() or `bits` bit times have passed."""
    end = now_ps() + bits * MBIT
    while not done() and now_ps() < end:
        await can.poll()
        can.status += await pop(can.spi, TX)
    await Timer(round(15 * MBIT), 'ps')
    await can.poll()
    can.status += await pop(can.spi, TX)


async def partner(can, ppm=0, name='node', **k):
    n = Node(can.pads, 'bus', name, MBIT * (1 + ppm * 1e-6), **k)
    spawn(n.run())
    await Timer(round(12 * MBIT), 'ps')
    return n


@cocotb.test(skip=GATES)
async def chip_indep_can_tx_random(dut):
    """Every kind of frame, sent once, checked bit by bit."""
    rng = seeded(dut, 'can_tx_random')
    can = await setup(dut, node=True)
    node = await partner(can)
    want = [random_frame(rng) for _ in range(cases(25))]
    agreed = 0
    for k, f in enumerate(want):
        since = now_ps()
        await can.send(f)
        await settle(can, lambda: len(can.status) > k)
        assert len(node.got) == k + 1 and node.got[k] == f, (f, node.got[k:], node.log)
        line = plain(f)[:-1]
        line[-8] = 0                                  # the partner's ACK
        assert node.raw[k] == line, (f, node.raw[k], line)
        assert len(can.status) == k + 1, can.status
        await Timer(12 * MBIT, 'ps')
        agreed += sigrok(can, f, since)
    assert not node.log and not can.got, (node.log, can.got)
    dut._log.info('%d frames, %d also read by sigrok; status words %s', len(want), agreed,
                  sorted({hex(s) for s in can.status}))


def sigrok(can, f, since):
    """What sigrok's `can` decoder reads on the bus since a time. It takes
    data bytes in remote frames and has its own rule for a DLC above 8, so
    those frames are left out."""
    if oracle is None or f.rtr or f.dlc > 8:
        return 0
    line = sampled(can.pads.history['bus'], since, now_ps(), MBIT // 20)
    got = [d for _, _, d in oracle.decode('can', line, 20_000_000, {'can_rx': 0},
                                          {'nominal_bitrate': 1_000_000})]
    assert [(d[1], d[2], d[3], bytes(d[4])) for d in got] == [
        (f.ident, 'data', f.dlc, f.data)], (f, got)
    return 1


def contest(rng, k):
    """Two frames that first differ in arbitration bit k. 0 to 10: the base
    ID. 11: RTR of a standard frame. 12: IDE, remote against extended.
    13 to 30: the ID extension. 31: RTR of an extended frame."""
    base = rng.getrandbits(11)
    low = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 3)))
    high = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 3)))
    if k < 11:
        bit = 1 << (10 - k)
        a, b = base & ~bit, base | bit
        keep = ~(bit - 1)
        a, b = [(x & keep) | rng.getrandbits(11) & (bit - 1) for x in (a, b)]
        out = []
        for ident, data in ((a, low), (b, high)):
            ext = rng.randrange(2)
            out.append(Frame(ident << 18 | rng.getrandbits(18) if ext else ident, ext, 0,
                             len(data), data))
        return out
    if k == 11:
        other = [Frame(base, 0, 1, 2, b''),
                 Frame(base << 18 | rng.getrandbits(18), 1, 0, len(high), high)]
        return [Frame(base, 0, 0, len(low), low), rng.choice(other)]
    if k == 12:
        return [Frame(base, 0, 1, 1, b''),
                Frame(base << 18 | rng.getrandbits(18), 1, 0, len(high), high)]
    top = base << 18
    if k < 31:
        bit = 1 << (30 - k)
        ext = rng.getrandbits(18)
        a = ext & ~(2 * bit - 1) | rng.getrandbits(18) & (bit - 1)
        b = ext & ~(2 * bit - 1) | bit | rng.getrandbits(18) & (bit - 1)
        return [Frame(top | a, 1, 0, len(low), low), Frame(top | b, 1, 0, len(high), high)]
    ident = top | rng.getrandbits(18)
    return [Frame(ident, 1, 0, len(low), low), Frame(ident, 1, 1, 3, b'')]


@cocotb.test(skip=GATES)
async def chip_indep_can_arbitration(dut):
    """The chip and a node start in the same bit. The contest is decided at
    a chosen bit of the arbitration field, won and lost."""
    rng = seeded(dut, 'can_arbitration')
    can = await setup(dut, node=True)
    node = await partner(can)
    todo = [(k, side) for k in range(32) for side in (0, 1)]
    if SCALE < 3:
        todo = sorted(rng.sample(todo, cases(12)))
    else:
        todo = todo * max(1, round(SCALE / 3))
    sent = 0
    for k, side in todo:
        pair = contest(rng, k)
        mine, theirs = pair[side], pair[1 - side]
        blocker = good(rng)
        a, b, c = len(node.got), len(node.sent), len(can.got)
        node.log.clear()
        node.send(blocker)
        await Timer(round(5 * MBIT), 'ps')
        await can.send(mine)
        node.send(theirs)
        sent += 1
        await settle(can, lambda: len(can.status) >= sent and len(can.got) >= c + 2)
        note = 'bit %d, chip %s: %s against %s; node log %s, node got %s, chip got %s' % (
            k, 'loses' if side else 'wins', mine, theirs, node.log, node.got[a:], can.got[c:])
        assert node.got[a:] == [mine], note
        assert node.sent[b:] == [blocker, theirs] and can.got[c:] == [blocker, theirs], note
        assert len(can.status) == sent, note
        want = [] if side else ['lost']
        assert [x[0] for x in node.log] == want, note
    dut._log.info('%d contests', len(todo))


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_can_race(dut):
    """The host asks for a frame at a random moment around the start of
    another node's frame. No frame may be damaged or lost."""
    rng = seeded(dut, 'can_race')
    can = await setup(dut, node=True)
    node = await partner(can)
    n, both = cases(25), 0
    for i in range(n):
        mine, theirs = good(rng), good(rng)
        if mine.ident >> 18 * mine.ext == theirs.ident >> 18 * theirs.ext:
            continue                                   # two senders never share an ID
        a, b, c, s = len(node.got), len(node.sent), len(can.got), len(can.status)
        node.log.clear()
        addr, words, go = host.can_node_tx_words(
            mine.ident, mine.data, bool(mine.ext), bool(mine.rtr), mine.dlc)
        await can.spi.write(addr, words)
        lead = rng.uniform(9, 16)                      # the push takes 11.5 bit times

        async def later():
            await Timer(round(lead * MBIT), 'ps')
            node.send(theirs)
        spawn(later())
        await can.spi.write(host.engine_addr(TX, host.TX_FIFO), [go])
        await settle(can, lambda: len(can.status) > s and len(node.sent) > b
                     and len(can.got) > c)
        note = 'lead %.3f bits: %s against %s; node log %s, node got %s, chip got %s' % (
            lead, mine, theirs, node.log, node.got[a:], can.got[c:])
        assert node.got[a:] == [mine] and can.got[c:] == [theirs], note
        assert not [x for x in node.log if x[0] == 'error'], note
        both += bool(node.log)
    dut._log.info('%d races, node lost arbitration in %d', n, both)


@cocotb.test(skip=GATES)
async def chip_indep_can_tx_errors(dut):
    """A dominant bit forced on a recessive bit of the chip's frame, after
    the arbitration field. The chip must let go of the bus before the next
    bit, start again after the error frame, and report the frame once."""
    rng = seeded(dut, 'can_tx_errors')
    can = await setup(dut, node=True)
    node = await partner(can)
    n, twice, skipped = cases(20), 0, 0
    for k in range(n):
        f = random_frame(rng, most=8 if SCALE > 1 else 2)
        line = encode(f)
        spots = [i for i, (b, field) in enumerate(line) if b and field not in ('arb', ACK)]
        tail = [i for i in spots if line[i][1] in ('del', 'adel', 'eof')]
        at = rng.choice(tail if rng.random() < 0.4 else spots)
        a = len(node.got)
        node.log.clear()
        node.starts.clear()
        node.jam = at
        await can.send(f)
        await settle(can, lambda: len(can.status) > k)
        note = '%s jammed at %d of %d (%s): log %s, got %s' % (
            f, at, len(line), line[at][1], node.log, node.got[a:])
        last = at == len(line) - 1
        # FV-01: after 9 dominant bits or more the retry comes too early.
        if max(n for _, n in can.pads.lows('bus', node.jammed)) > 8.5 * MBIT:
            skipped += 1
            await Timer(round(200 * MBIT), 'ps')
            continue
        # Receivers take a frame with an error in the last bit of EOF, and
        # its sender repeats it. ISO 11898-1 accepts that double delivery.
        assert node.got[a:] == [f] or last and node.got[a:] == [f, f], note
        twice += len(node.got) - a - 1
        assert len(can.status) == k + 1 and not can.got, note
        assert not [x for x in node.log if x[0] == 'early'], note
        if len(node.starts) > 1:
            assert not can.pads.drove('txd', node.jammed + 1.25 * MBIT,
                                      node.starts[1] - 0.25 * MBIT), note + ' still driving'
        elif not last:
            raise AssertionError(note + ' no retry')
    dut._log.info('%d frames, %d delivered twice, %d left out for FV-01',
                  n, twice, skipped)


async def alone(can, f, tries):
    """The chip sends f on an empty bus. Returns the bits between the end of
    EOF of each try and the next start of frame."""
    falls, last = [], [now_ps()]

    def saw(net, level):
        if net == 'bus':
            if level == 0 and now_ps() - last[0] > 8 * MBIT:
                falls.append(now_ps())
            last[0] = now_ps()
    can.pads.watch.append(saw)
    await can.send(f)
    while len(falls) <= tries:
        await Timer(MBIT, 'ps')
    can.pads.watch.remove(saw)
    length = len(encode(f)) * MBIT
    return [(b - a - length) / MBIT for a, b in zip(falls, falls[1:])]


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_can_no_ack(dut):
    """An empty bus: the chip repeats the frame and reports nothing. A node
    that joins then gets the frame once and ends the repeats."""
    rng = seeded(dut, 'can_no_ack')
    can = await setup(dut, node=True)
    for k in range(cases(4)):
        f = random_frame(rng, most=2)
        await alone(can, f, rng.randrange(1, 5))
        assert not await pop(can.spi, TX), 'reported without an ACK'
        await Timer(round(rng.uniform(0, 60) * MBIT), 'ps')
        node = Node(can.pads, 'bus', 'node%d' % k, MBIT)
        spawn(node.run())
        can.status.clear()
        await settle(can, lambda: can.status)
        await Timer(round(60 * MBIT), 'ps')
        assert node.got == [f] and len(can.status) == 1, (f, node.got, node.log, can.status)
        node.mute = True


@cocotb.test(skip=GATES, expect_fail=True)     # FV-02
async def chip_indep_can_no_ack_gap(dut):
    """A repeat keeps the intermission: at least 3 bits after EOF."""
    rng = seeded(dut, 'can_no_ack_gap')
    gaps = []
    for _ in range(cases(3)):
        can = await setup(dut, node=True)
        gaps += await alone(can, random_frame(rng, most=2), 3)
    dut._log.info('%d repeats, %.2f to %.2f bits after EOF', len(gaps), min(gaps), max(gaps))
    assert min(gaps) > 2.8, 'a repeat starts %.2f bits after EOF' % min(gaps)


@cocotb.test(skip=GATES, expect_fail=True)     # FV-01
async def chip_indep_can_after_flags(dut):
    """Error flags of 6 to 14 dominant bits while the chip has a frame to
    send: it waits for 8 bits of delimiter and the intermission."""
    seeded(dut, 'can_after_flags')
    early = []
    for n in (9,) if SHORT else range(6, 15):
        can = await setup(dut, node=True)
        gen = [1] * 5 + plain(Frame(0x555, 0, 0, 2, b'\x55\xaa'))[:32] + [0] * n
        while gen[-n - 1] == 0:
            gen.pop(-n - 1)

        async def ask():
            await can.send(Frame(0x7FF, 0, 0, 0, b''))
        spawn(ask())
        await play(can.pads, gen, MBIT)
        end = now_ps()
        await Timer(round(16 * MBIT), 'ps')
        first = [(t - end) / MBIT for t, _ in can.pads.lows('txd', end)]
        assert len(first) and first[0] < 14, 'no frame after %d dominant bits' % n
        if first[0] < 10.8:
            early.append('%.2f bits after %d dominant' % (first[0], n))
    assert not early, early


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_can_listen(dut):
    """Event flag 0 set by the host: no ACK and no delivery. Cleared: both."""
    rng = seeded(dut, 'can_listen')
    can = await setup(dut)
    for _ in range(cases(4)):
        f, g = good(rng), good(rng)
        await can.spi.write(host.global_addr(host.G_FLAGS_SET), [1])
        seen = await play(can.pads, [1] * 15 + plain(f) + [1] * 11, MBIT)
        assert [a for a, _ in seen] == [1] * 15 + plain(f) + [1] * 11, 'acknowledged'
        await can.poll()
        assert not can.got, can.got
        await can.spi.write(host.global_addr(host.G_FLAGS_CLR), [1])
        assert await check_stream(can, [('listen', [1] * 11 + plain(g))]) == 1


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_can_rx_join(dut):
    """The receiver starts in the middle of a frame: it leaves that frame
    alone and takes the next one."""
    rng = seeded(dut, 'can_rx_join')
    can = await setup(dut)
    for _ in range(cases(8)):
        control = host.engine_addr(RX, host.CONTROL)
        await can.spi.write(control, [host.CTRL_STOP])
        await can.spi.write(control, [host.CTRL_FIFO_CLEAR])
        f, g = random_frame(rng, most=2), good(rng)
        bits = plain(f)
        begin = rng.uniform(1, len(bits) - 22)      # writing CONTROL takes about 12 bits

        async def go():
            await Timer(round((begin + 10) * MBIT), 'ps')
            await start(can.spi, RX)
        cocotb.start_soon(go())
        seen = await play(can.pads, [1] * 10 + bits + [1] * 3, MBIT)
        assert [a for a, _ in seen] == [1] * 10 + bits + [1] * 3, (f, begin, 'acknowledged')
        assert await check_stream(can, [('join %.1f %s' % (begin, f), plain(g))]) == 1


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_can_rx_slow_host(dut):
    """Nine frames and a host that reads nothing. What it then finds must be
    whole frames in order, and traffic must go on."""
    rng = seeded(dut, 'can_rx_slow_host')
    can = await setup(dut)
    for _ in range(cases(2)):
        frames = [random_frame(rng, most=3) for _ in range(9)]
        acked = []
        for f in frames:
            bits = [1, 1, 1] + plain(f)
            seen = await play(can.pads, bits, MBIT)
            acked.append(seen[-9][0] == 0)
        await Timer(round(11 * MBIT), 'ps')
        for _ in range(6):
            await can.poll()
        got = can.got[:]
        can.got.clear()
        flags = (await can.spi.read(host.global_addr(host.G_IRQ_STATUS)))[0]
        dut._log.info('delivered %s, acknowledged %s, IRQ_STATUS %#x', [
            frames.index(f) if f in frames else f for f in got], acked, flags)
        assert got == frames[:len(got)] and len(got) >= 2, got
        assert await check_stream(can, [('after', [1] * 11 + plain(good(rng)))]) == 1


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_can_transceiver(dut):
    """Contests with a slow transceiver: 0 to 125 ns each way, 250 ns for the
    loop, about the most ISO 11898-2 allows."""
    rng = seeded(dut, 'can_transceiver')
    for delay in ([0, 125] if SCALE <= 1 else [0, 25, 75, 100, 125]):
        can = await setup(dut, node=True, delay=delay)
        node = await partner(can)
        for s in range(cases(4)):
            k = rng.randrange(32)
            side = rng.randrange(2)
            pair = contest(rng, k)
            blocker = good(rng)
            node.got.clear()
            node.sent.clear()
            can.got.clear()
            node.log.clear()
            node.send(blocker)
            await Timer(round(5 * MBIT), 'ps')
            await can.send(pair[side])
            node.send(pair[1 - side])
            await settle(can, lambda: len(can.status) > s and len(can.got) >= 2)
            note = '%d ns, bit %d, side %d: %s; log %s, node got %s, chip got %s' % (
                delay, k, side, pair, node.log, node.got, can.got)
            assert node.got == [pair[side]] and can.got == [blocker, pair[1 - side]], note
            assert not [x for x in node.log if x[0] != 'lost'], note


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_can_rates(dut):
    """Other bit times, also ones that are not a multiple of 60 clocks."""
    rng = seeded(dut, 'can_rates')
    rates = [120, 75.3] if SCALE <= 1 else [120, 75.3, 60.5, 240, 480, 91.7, 333.3]
    for clocks in rates:
        T = clocks * CLOCK_PS
        can = await setup(dut, bit_clocks=clocks, node=True)
        streams = [('%s clocks' % clocks, [1] * 30 + plain(random_frame(rng, most=3)))
                   for _ in range(cases(3))]
        await check_stream(can, streams, T=T)
        node = Node(can.pads, 'bus', 'node', T)
        spawn(node.run())
        await Timer(round(12 * T), 'ps')
        for _ in range(cases(3)):
            f = random_frame(rng, most=3)
            node.got.clear()
            can.status.clear()
            await can.send(f)
            for _ in range(200):
                can.status += await pop(can.spi, TX)
                if can.status:
                    break
            await Timer(round(12 * T), 'ps')
            assert node.got == [f] and not node.log, (clocks, f, node.got, node.log)


@cocotb.test(skip=GATES)
async def chip_indep_can_soak(dut):
    """Two nodes with their own clocks and the chip, all sending at will.
    Everybody must receive everything, in order and once."""
    rng = seeded(dut, 'can_soak')
    can = await setup(dut, node=True)
    a = await partner(can, ppm=rng.choice([-1000, 1000]), name='a')
    b = await partner(can, ppm=rng.randrange(-1000, 1000), name='b')
    mine, rounds = [], cases(6)

    def tagged(who):
        """An ID that no other node uses, so that contests always end."""
        f = random_frame(rng, most=4)
        shift = 18 if f.ext else 0
        base = (f.ident >> shift) & ~3 | who
        return f._replace(ident=base << shift | f.ident & (1 << shift) - 1)
    sent = {0: [], 1: []}
    for k in range(rounds):
        for who, node in ((0, a), (1, b)):
            for _ in range(rng.randrange(0, 3)):
                f = tagged(who)
                sent[who].append(f)
                node.send(f)
        f = tagged(2)
        mine.append(f)
        await can.send(f)
        await settle(can, lambda: len(can.status) > k and not a.queue and not b.queue,
                     bits=6000)
        assert len(can.status) == k + 1 and not a.queue and not b.queue, (a.log, b.log)

    def of(frames, who):
        return [f for f in frames if (f.ident >> (18 if f.ext else 0)) & 3 == who]
    for name, got, others in (('a', a.got, {1: sent[1], 2: mine}),
                              ('b', b.got, {0: sent[0], 2: mine}), ('chip', can.got, sent)):
        for who, want in others.items():
            assert of(got, who) == want, '%s from %d: %s, expected %s' % (
                name, who, of(got, who), want)
        assert len(got) == sum(map(len, others.values())), name
    errors = [x for x in a.log + b.log if x[0] != 'lost']
    assert not errors, errors
    dut._log.info('%d frames, %d lost contests of the nodes',
                  len(mine) + len(sent[0]) + len(sent[1]), len(a.log) + len(b.log))
