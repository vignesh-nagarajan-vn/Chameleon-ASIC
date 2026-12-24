# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/usb_ls, written from USB 2.0 without seeing
the programs or their first tests. The README did not give the host words;
they came from the first session and were checked at the pins."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, SCALE, SHORT, cases, host, levels, load, now_ps, pop, program, push,
                   reset, seeded, spawn, start)
from indep_usb import (ACK, BIT, CROSSINGS, DATA0, DATA1, IN, NAK, OUT, SETUP, SOF, STALL, Bus, data,
                       drive, ends_stuffed, parse, pid_bits, states, token)

TX, RX = 0, 1
CRC16 = host.lane_crc_preset('a', 16, 0x8005, 0xFFFF, 0xFFFF, 0x800D)
CRC5 = host.lane_crc_preset('b', 5, 0x05, 0x1F, 0x1F, 0x0C)
DP, DM = 1, 0                     # uo_out and ui_in bits; the lane's line_p is D-


async def setup_tx(dut, name):
    spi = await reset(dut)
    for r, v in [(host.L_DIV, 40 << 8), (host.L_CTRL, host.lane_ctrl(16, False, 6, 0))] + \
            CRC16 + CRC5:
        await spi.write(host.lane_addr(0, r), [v])
    await spi.write(host.xbar_out_addr(DM), [host.route(host.src_lane(0))])
    await spi.write(host.xbar_out_addr(DP), [host.route(host.src_lane(0, True))])
    await load(spi, TX, program('usb_ls/' + name), 0x100, autopull=True)
    await start(spi, TX)
    await Timer(5, 'us')
    bus = Bus(dut, DP, DM)
    assert bus.log[0][1] == 'J', 'the idle bus is not J'
    spawn(bus.run())
    return spi, bus


def packed(payload):
    return [int.from_bytes(payload[i:i + 4], 'little') for i in range(0, len(payload), 4)]


def pid_byte(pid):
    return sum(b << k for k, b in enumerate(pid_bits(pid)))


async def feed(spi, words):
    """All that fits in one SPI frame, then word by word: the program does not
    wait in the middle of a packet."""
    while (await levels(spi, TX))[0]:
        pass
    await spi.write(host.engine_addr(TX, host.TX_FIFO), words[:2])
    for w in words[2:]:
        await push(spi, TX, w)


def payload(rng, most):
    fill = rng.choice([None, None, 0xFF, 0x00, 0x7E])      # 0xFF needs stuffing
    return bytes(rng.randrange(256) if fill is None else fill
                 for _ in range(rng.randrange(1, most + 1)))


def check(bus, want, gap=0.9):
    got = [(a, b, parse(line)) for a, b, line in bus.packets()]
    assert [p for _, _, p in got] == want, (got, want)
    for (_, end, _), (begin, _, _) in zip(got, got[1:]):
        assert begin - end >= gap * BIT, '%.2f bits between packets' % ((begin - end) / BIT)


@cocotb.test(skip=GATES)
async def chip_indep_usb_ls_tx(dut):
    """Data packets of 1 to 8 bytes with every kind of stuffing."""
    rng = seeded(dut, 'usb_ls_tx')
    spi, bus = await setup_tx(dut, 'usb_ls_tx.cham')
    want = []
    for _ in range(cases(40)):
        pid, body = rng.choice([DATA0, DATA1]), payload(rng, 8)
        await feed(spi, [0x80 | pid_byte(pid) << 8 | len(body) - 1 << 16] + packed(body))
        want.append((pid, body))
    await Timer(150, 'us')
    check(bus, want)


@cocotb.test(skip=GATES)
async def chip_indep_usb_ls_packets(dut):
    """Tokens, data and handshakes in random order through both CRC presets."""
    rng = seeded(dut, 'usb_ls_packets')
    spi, bus = await setup_tx(dut, 'usb_ls_packets.cham')
    want = []
    for _ in range(cases(80)):
        pid = rng.choice([OUT, IN, SOF, SETUP, DATA0, DATA1, ACK, NAK, STALL])
        head = 0x80 | pid_byte(pid) << 8
        if pid in (DATA0, DATA1):
            body = payload(rng, 8)
            words = [head | len(body) - 1 << 18] + packed(body)
        elif pid in (ACK, NAK, STALL):
            body, words = None, [head | 2 << 16]
        else:
            body = rng.choice([(0, 0), (127, 15), (rng.randrange(128), rng.randrange(16))])
            words = [head | 1 << 16 | (body[0] | body[1] << 7) << 18]
        await feed(spi, words)
        want.append((pid, body))
    await Timer(150, 'us')
    check(bus, want)


@cocotb.test(skip=GATES)
async def chip_indep_usb_ls_tx_gap(dut):
    """7.1.18.1: at least 2 bit times from the end of SE0 to the next SYNC,
    here between a token and its data packet, as a host sends them."""
    rng = seeded(dut, 'usb_ls_tx_gap')
    spi, bus = await setup_tx(dut, 'usb_ls_packets.cham')
    body = payload(rng, 4)
    await spi.write(host.engine_addr(TX, host.TX_FIFO), [
        0x80 | pid_byte(SETUP) << 8 | 1 << 16 | 5 << 18,
        0x80 | pid_byte(DATA0) << 8 | len(body) - 1 << 18])
    await push(spi, TX, packed(body)[0])
    await Timer(150, 'us')
    check(bus, [(SETUP, (5, 0)), (DATA0, body)], 1.9)


class Host:
    """A sender on ui_in and the words of the receiving engine."""

    def __init__(self, spi):
        self.spi, self.words, self.busy = spi, [], True
        self.empty = 0            # times the FIFO was found empty
        self.put(0, 1)

    def put(self, dp, dm):
        self.spi._pin(DP, dp)
        self.spi._pin(DM, dm)

    async def read(self):
        while self.busy:
            new = await pop(self.spi, RX)
            self.words += new
            self.empty += not new
        self.words += await pop(self.spi, RX)

    def take(self, sizes):
        """[(bytes, status)] of packets of the sizes sent. The sizes must be
        known: a data word can look like a status word (FV-11)."""
        out, words = [], list(self.words)
        for n in sizes:
            k = (n + 3) // 4
            assert len(words) > k, 'the words end before %d bytes' % n
            full = b''.join(w.to_bytes(4, 'big') for w in words[:k])
            if n % 4:
                assert words[k - 1] >> 8 * (n % 4) == 0, hex(words[k - 1])
                full = full[:-4] + full[-(n % 4):]
            assert words[k] >> 16 == 0 and words[k] & 0xFF == n, (
                'packet %d of %d bytes: %s' % (len(out), n, [hex(w) for w in words[:k + 2]]))
            out.append((full, words[k] >> 8))
            words = words[k + 1:]
        assert not words, 'words left: %s' % [hex(w) for w in words]
        return out


async def setup_rx(dut):
    spi = await reset(dut)
    # KJKJKJKK decodes to seven 0s and a 1.
    for r, v in [(host.L_DIV, 40 << 8), (host.L_CTRL, host.lane_ctrl(16, False, 6, 0)),
                 (host.L_SYNC, host.lane_sync(0b00000001, 8))] + CRC16:
        await spi.write(host.lane_addr(1, r), [v])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(
        lane1_p=host.in_pin_ui(DM), lane1_n=host.in_pin_ui(DP))])
    h = Host(spi)
    await load(spi, RX, program('usb_ls/usb_ls_rx.cham'), 0x100, autopush=True,
               in_right=False)
    await start(spi, RX)
    await Timer(20, 'us')
    return h


def octets(bits):
    return bytes(sum(b << k for k, b in enumerate(bits[i:i + 8]))
                 for i in range(0, len(bits), 8))


@cocotb.test(skip=GATES)
async def chip_indep_usb_ls_rx(dut):
    """Random packets of every kind, 2 bits apart and more, from a sender up to
    1.5% off (7.1.11) with edges up to 75 ns early or late, and data packets
    with one bit flipped."""
    rng = seeded(dut, 'usb_ls_rx')
    h = await setup_rx(dut)
    task = cocotb.start_soon(h.read())
    want, waited = [], True
    for k in range(cases(60)):
        kind = rng.randrange(8)
        if kind == 0:
            bits = pid_bits(rng.choice([ACK, NAK, STALL]))
        elif kind == 1:
            bits = token(rng.choice([OUT, IN, SETUP]), rng.randrange(128), rng.randrange(16))
        else:
            body = b'' if rng.random() < 0.1 else payload(rng, 8)
            bits = data(rng.choice([DATA0, DATA1]), body)
        good = kind > 1
        if kind == 2:                       # after the PID
            bits[rng.randrange(8, len(bits))] ^= 1
            good = False
        bit = BIT * (1 + rng.uniform(-0.015, 0.015))
        line = states(bits)
        t = now_ps() + 100_000
        for i, s in enumerate(line):
            if i == 0 or s != line[i - 1]:
                jitter = rng.uniform(-75_000, 75_000)
                await Timer(max(1, round(t + i * bit + jitter) - now_ps()), 'ps')
                h.put(*{'J': (0, 1), 'K': (1, 0), '0': (0, 0)}[s])
        await Timer(round(rng.choice([3, 3, 4, 10, 40]) * bit), 'ps')
        # The RX FIFO holds two words. While it is full the program waits and
        # misses what comes, so the host must have emptied it.
        waited = len(bits) > 24 or not waited
        if waited:
            n = h.empty
            while h.empty < n + 2:
                await Timer(1, 'us')
        # CRC_OK means nothing after a handshake, which has no CRC.
        want.append((octets(bits), good if kind else None))
    await Timer(60, 'us')
    h.busy = False
    await task
    got = h.take([len(b) for b, _ in want])
    dut._log.info('%d packets', len(want))
    got = [(b, None if len(b) == 1 else bool(s & 0x80)) for b, s in got]
    assert got == want, [
        (k, g, w) for k, (g, w) in enumerate(zip(got, want))
        if g != w][:3] or (len(got), len(want))


@cocotb.test(skip=GATES)
async def chip_indep_usb_ls_rx_skew(dut):
    """The two lines of the cable do not change together (7.1.4, TLST): SE0 or
    SE1 of 15 to 205 ns at each change of the data, in four ways. Written after
    the program had been read, because usb_break had a fault here (FV-41)."""
    rng = seeded(dut, 'usb_ls_rx_skew')
    h = await setup_rx(dut)
    bad = []
    for skew in (15, 30, 60, 120, 205):
        for kind in CROSSINGS:
            sent = [data(DATA0, payload(rng, 8)) for _ in range(cases(5))]
            while not ends_stuffed(sent[-1]):       # a change just before the EOP
                sent[-1] = data(DATA1, rng.randbytes(8))
            broken = data(DATA1, payload(rng, 8))
            broken[rng.randrange(8, len(broken))] ^= 1
            sent += [broken, token(IN, rng.randrange(128), rng.randrange(16))]
            for k, bits in enumerate(sent):
                h.words, h.busy = [], True
                task = cocotb.start_soon(h.read())
                await drive(h.put, states(bits), BIT * (1 + rng.uniform(-0.015, 0.015)),
                            skew * 1000, kind)
                await Timer(rng.randrange(25_000, 27_000), 'ns')
                h.busy = False
                await task
                want = (octets(bits), bits is not broken and len(bits) > 24)
                try:
                    got = h.take([len(want[0])])
                    assert (got[0][0], bool(got[0][1] & 0x80)) == want, (got, want)
                except AssertionError as e:
                    bad.append((skew, kind, k, str(e).split('\n')[0]))
    for b in bad[:20]:
        dut._log.info('%s', b)
    assert not bad, '%d packets, the first %s' % (len(bad), bad[0])


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_usb_ls_rx_line(dut):
    """What a bus does between packets: the low-speed keep-alive (an EOP with
    no packet), a reset, and a packet cut off. The next good packet must be
    received whole."""
    rng = seeded(dut, 'usb_ls_rx_line')
    h = await setup_rx(dut)
    for k in range(cases(8)):
        for name in ('keep-alive', 'reset', 'cut'):
            body = payload(rng, 8)
            if name == 'keep-alive':
                line = ['0', '0', 'J']
            elif name == 'reset':
                line = ['0'] * 200 + ['J']
            else:
                line = states(data(DATA0, body))
                line = line[:rng.randrange(4, len(line) - 4)] + ['0', '0', 'J']
            h.words, h.busy = [], True
            task = cocotb.start_soon(h.read())
            await drive(h.put, line, BIT)
            await Timer(20, 'us')
            before = len(h.words)
            await drive(h.put, states(data(DATA1, body)), BIT)
            await Timer(60, 'us')
            h.busy = False
            await task
            if k == 0:
                dut._log.info('%s: words %s, then %s', name, [hex(w) for w in h.words[:before]],
                              [hex(w) for w in h.words[before:]])
            tail = h.words[-(1 + (len(body) + 6) // 4):]
            h.words = tail
            want = octets(data(DATA1, body))
            got = h.take([len(want)])
            assert [b for b, _ in got] == [want] and got[0][1] & 0x80, (name, got, want)


@cocotb.test(skip=GATES)
async def chip_indep_usb_ls_rx_no_eop(dut):
    """A packet that stops without an EOP, then 200 idle bits. Seven 1s in a
    row are a bit stuff violation (7.1.9): the receiver ignores that packet, and
    the next one must be received."""
    seeded(dut, 'usb_ls_rx_no_eop')
    h = await setup_rx(dut)
    task = cocotb.start_soon(h.read())
    await drive(h.put, states(data(DATA0, bytes(range(8))))[:40] + ['J'] * 200, BIT)
    before = len(h.words)
    good = data(DATA1, b'\x12\x34\x56')
    await drive(h.put, states(good), BIT)
    await Timer(80, 'us')
    h.busy = False
    await task
    dut._log.info('words before %s, after %s', [hex(w) for w in h.words[:before]],
                  [hex(w) for w in h.words[before:]])
    want = octets(good)
    assert h.words[-3:-1] == [int.from_bytes(want[:4], 'big'),
                              int.from_bytes(want[4:], 'big')], 'the good packet is lost'


@cocotb.test(skip=GATES, expect_fail=True)     # FV-11
async def chip_indep_usb_ls_rx_end_word(dut):
    """The host can tell the end of a packet from its data. Here a packet of 7
    bytes begins with the same two words as a whole packet of 1 byte."""
    seeded(dut, 'usb_ls_rx_end_word')
    h = await setup_rx(dut)
    seen = []
    for body in (b'\x55', b'\x55\x80\x80\x00\x00\xab\x04'):
        h.words, h.busy = [], True
        task = cocotb.start_soon(h.read())
        await drive(h.put, states(data(DATA0, body)), BIT)
        await Timer(80, 'us')
        h.busy = False
        await task
        seen.append(h.words)
        dut._log.info('%s: %s', body.hex(), [hex(w) for w in h.words])
    assert seen[0] != seen[1][:len(seen[0])], 'the words are the same'


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_usb_ls_tx_long(dut):
    """How long a data packet can be with this host. The README gives 256
    bytes for the program and warns about the host's speed."""
    rng = seeded(dut, 'usb_ls_tx_long')
    good = []
    for n in (8, 12, 16, 24, 32, 64, 256) if SCALE > 1 else (8, 12, 16):
        spi, bus = await setup_tx(dut, 'usb_ls_tx.cham')
        body = rng.randbytes(n)
        await feed(spi, [0x80 | pid_byte(DATA0) << 8 | n - 1 << 16] + packed(body))
        await Timer(200, 'us')
        try:
            check(bus, [(DATA0, body)])
            good.append(n)
        except (AssertionError, ValueError, IndexError):
            pass
    dut._log.info('data bytes that arrive: %s', good)
    assert 8 in good
