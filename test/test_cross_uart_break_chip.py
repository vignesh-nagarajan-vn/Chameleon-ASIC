"""Cross test of programs/uart_break by a session that did not write it and
did not open the program, its host code or its test. It read the README,
docs/isa.md, docs/host-interface.md and docs/architecture.md only.

Sources of the rules, opened for this test:
[R]  programs/uart_break/README.md.
[TI] TL16C550C datasheet, SLLS177I. 7.2: a sender may send one more byte
     after flow control says wait. 7.3 and figure 7-2: a sender looks at CTS
     before each byte, ends the byte under way and sends no next one. Line
     status register: a break gives one zero byte, and after a framing error
     the next start bit is found again. Features: false start bits are
     detected.
[SAM] SAM9X60 data sheet, 8.3.7.3.3, asynchronous receiver: with 16 samples
     per bit a start bit is one from the eighth low sample on.
[AN] Maxim application note 2141: a UART finds its place again at every start
     bit, and both sides together may be 2 % off (3/16 of a bit at the stop
     bit) in the bad case. The chip is one side, so it gets half: 0.1 bit.
From knowledge, not from a document: 8N1 is a low start bit, 8 data bits with
bit 0 first, and at least one high stop bit. The line rests high.
"""

import os

import cocotb

from chameleon import asm, host, serialbreak
from test import reset
from blind_bench import ROOT, Bench, in_code, out, rng, ui

RX, TX = 0, 1                       # engines
FROM_SENDER, RTS = ui(0), ui(1)     # RTS of the receiver, low = go
LINE, CTS, IRQ = out(0), out(1), out(6)
BAUD = 460800
LIMITS = [0x00, 0xFF, 0x55, 0x80, 0x01, 0xAA, 0x7F, 0xFE]


class Rig:
    """The chip between a sender and a receiver, and the host."""

    def __init__(self, dut, baud):
        self.dut, self.baud, self.bit = dut, baud, 1e6 / baud
        self.sent, self.ended = [], 0       # bytes begun, bytes complete
        self.got, self.starts = [], []      # what the receiver read
        self.begun = 0                      # start edges at the receiver
        self.held_by_cts = 0

    async def begin(self, rx_speed=1.0):
        b = self.b = Bench(self.dut, await reset(self.dut))
        b.drive(FROM_SENDER, 1)
        b.drive(RTS, 0)
        p = self.p = asm.assemble_file(
            os.path.join(ROOT, 'programs', 'uart_break', 'uart_break.cham'))[0]
        await b.spi.write(p.base, p.words)
        # Memory starts as X in simulation. A read also looks one word ahead.
        await b.spi.write(self.at('ring'), [0] * (serialbreak.RING + 1))
        for pin, k in ((LINE, 0), (CTS, 1)):
            await b.spi.write(host.xbar_out_addr(pin), [host.route(host.src_engine(TX, k))])
        for e, pin, cfg in zip((RX, TX), (FROM_SENDER, RTS),
                               serialbreak.configs(p, self.baud)):
            await b.spi.write(host.xbar_in_addr(e), [host.input_selects([in_code(pin)])])
            await b.spi.write(host.engine_addr(e, host.CFG0), cfg)
        await b.spi.write(host.global_addr(host.G_IRQ_MASK), [1 << TX])
        await b.start(RX, TX)
        cocotb.start_soon(self._receiver(self.bit / rx_speed))
        return self

    def at(self, label):
        return self.p.labels[label]

    # The partners.

    async def byte(self, value, speed=1.0, stop=1):
        """One byte from the sender. `stop` 0 breaks the stop bit."""
        b, t = self.b, self.b.us()
        self.sent.append(value)
        for v in [0] + [value >> n & 1 for n in range(8)] + [stop]:
            b.drive(FROM_SENDER, v)
            t += self.bit / speed
            await b.wait(t - b.us())
        self.ended += 1
        b.drive(FROM_SENDER, 1)

    async def send(self, data, speed=1.0, after=0):
        """Back to back bytes with one stop bit. When CTS is high before a
        byte, `after` more bytes still go out, then the sender waits."""
        credit = after
        for value in data:
            if self.b.pin(CTS):
                if credit:
                    credit -= 1
                else:
                    self.held_by_cts += 1
                    waited = await self.b.until(CTS, 0, timeout=10000)
                    assert waited is not None, 'CTS never came back'
                    credit = after
            else:
                credit = after
            await self.byte(value, speed)

    def sender(self, *args, **kw):
        return cocotb.start_soon(self.send(*args, **kw))

    async def _receiver(self, bit):
        """Samples the middle of each bit with its own clock, from each start
        edge on."""
        b = self.b
        while True:
            await b.until(LINE, 1)
            await b.until(LINE, 0)
            start, bits = b.us(), []
            self.begun += 1
            for k in range(10):
                await b.wait(start + (k + 0.5) * bit - b.us())
                bits.append(b.pin(LINE))
            assert bits[0] == 0, 'glitch on the line at %.2f us' % start
            assert bits[9] == 1, 'no stop bit at %.2f us, bits %s' % (start, bits)
            self.starts.append(start)
            self.got.append(sum(v << k for k, v in enumerate(bits[1:9])))

    async def drain(self, count, timeout=None):
        """Wait until the receiver has `count` bytes, then see that no more
        come."""
        end = self.b.us() + (timeout or (count - len(self.got) + 12) * 11 * self.bit)
        while len(self.got) < count:
            assert self.b.us() < end, 'got %d of %d bytes: %s' % (
                len(self.got), count, bytes(self.got).hex(' '))
            await self.b.wait(self.bit)
        await self.b.wait(12 * self.bit)
        assert not self.b.pin(IRQ), 'a stop nobody asked for'
        self.electrical()

    def electrical(self):
        """The line rests high from the start on. [AN] every edge within 0.1 bit of
        its place from the start edge. The stop bit is one bit or more."""
        edges = self.b.edges(LINE)
        assert edges[0][1] == 1, 'the line does not rest high after the start'
        worst, k = 0, 1
        for n, start in enumerate(self.starts):
            assert abs(edges[k][0] - start) < 0.001 and edges[k][1] == 0, (n, edges[k], start)
            k += 1
            while k < len(edges) and edges[k][0] < start + 9.5 * self.bit:
                place = (edges[k][0] - start) / self.bit
                worst = max(worst, abs(place - round(place)))
                assert round(place) >= 1, 'glitch in byte %d' % n
                k += 1
        gaps = [(y - x) / self.bit for x, y in zip(self.starts, self.starts[1:])]
        assert worst < 0.1, 'an edge is %.3f bit off' % worst
        assert not gaps or min(gaps) > 9.95, 'stop bit too short: %.3f' % min(gaps)
        self.dut._log.info('line: %d bytes, worst edge %.3f bit, start to start %s bits' % (
            len(self.got), worst, '%.2f or more' % min(gaps) if gaps else '-'))

    # The host.

    async def slot(self, words):
        """Writes one slot in the order `serialbreak.writes` gives."""
        for addr, data in serialbreak.writes(*words):
            await self.b.spi.write(addr, data)

    async def stop(self, index, timeout=None):
        """Wait for a stop before byte `index` of the stream (from 0).
        Returns the places of the waiting bytes, checked against the sender."""
        b = self.b
        waited = await b.until(IRQ, 1, timeout or 60 * 11 * self.bit)
        assert waited is not None, 'no stop before byte %d, receiver has %s' % (
            index, bytes(self.got).hex(' '))
        assert b.pin(LINE) == 1, 'interrupt inside a byte'
        (status,) = await b.spi.read(host.global_addr(host.G_IRQ_STATUS))
        assert status == 1 << TX, hex(status)
        await b.wait(self.bit)              # the receiver ends its last byte
        assert len(self.got) == index, 'stopped before byte %d, not %d' % (
            len(self.got), index)
        low = self.ended
        head = (await b.spi.read(self.at('head')))[0]
        tail = (await b.spi.read(self.at('tail')))[0]
        high = len(self.sent)
        places = serialbreak.waiting(self.p, head, tail)
        # The byte that has just ended may still be on its way into the ring.
        assert low - 1 <= index + len(places) <= high, (low, index, len(places), high)
        assert places, 'nothing waits at a stop'
        values = []
        for run in runs(places):
            values += await b.spi.read(run[0], len(run))
        assert values == self.sent[index:index + len(places)], (
            'waiting', [hex(v) for v in values], bytes(self.sent[index:]).hex(' '))
        return places

    async def go(self):
        """[R] clear the interrupt (sticky clear), then write 0 to hold."""
        assert self.b.pin(LINE) == 1
        assert self.b.pin(IRQ) == 1
        await self.b.spi.write(host.engine_addr(TX, host.CONTROL), [host.CTRL_STICKY_CLEAR])
        await self.b.spi.write(self.at('hold'), [0])

    async def edit(self, place, value):
        await self.b.spi.write(place, [value])


def runs(places):
    """Groups of places that follow each other: the ring wraps."""
    groups = []
    for p in places:
        if groups and p == groups[-1][-1] + 1:
            groups[-1].append(p)
        else:
            groups.append([p])
    return groups


@cocotb.test()
async def cross_uart_break_stream(dut):
    """No breakpoint: 40 bytes 2 % fast and 40 bytes 2 % slow, back to back
    with one stop bit [R: up to 2 % off at 460,800], across the 64 places of
    the ring. All arrive in order, and CTS stays at go: nothing is held."""
    s = await Rig(dut, BAUD).begin(rx_speed=1.01)
    r = rng('uart_break stream')
    data = LIMITS + [r.randrange(256) for _ in range(64)] + LIMITS
    await s.send(data[:40], speed=1.02)
    await s.send(data[40:], speed=0.98)
    await s.drain(len(data))
    assert s.got == data
    assert [lv for _, lv in s.b.edges(CTS)] == [0], 'CTS moved'


@cocotb.test()
async def cross_uart_break_edges_of_burst(dut):
    """Stops on the first byte after the start, on two bytes in a row and on
    the last byte of a burst [R]. The byte changes, the count does not."""
    s = await Rig(dut, BAUD).begin(rx_speed=0.99)
    r = rng('uart_break edges')
    first, twin, last = r.sample(range(1, 256), 3)
    other = [v for v in range(256) if v not in (first, twin, last)]
    data = [first] + r.sample(other, 5) + [twin, twin] + r.sample(other, 4) + [last]
    want, new = list(data), r.sample(other, 4)
    for n, v in enumerate((first, twin, last)):
        await s.slot(serialbreak.value(s.p, n, v))
    s.sender(data, speed=1.02)
    for index, value in zip((0, 6, 7, 12), new):
        places = await s.stop(index)
        await s.edit(places[0], value)
        want[index] = value
        await s.go()
    await s.drain(len(data))
    assert s.got == want


@cocotb.test()
async def cross_uart_break_pair(dut):
    """`pair` compares with the byte before as the receiver got it [R]: a
    changed byte counts with its new value, a long pause does not matter,
    "aaa" stops twice for (a, a). The first byte after the start has no byte
    before it, so no pair matches it."""
    s = await Rig(dut, BAUD).begin()
    r = rng('uart_break pair')
    a, x, y, c, z = r.sample(range(1, 255), 5)
    # No byte came before x. Neither 0, 0xFF nor x itself may count as one.
    for n, before in enumerate((0, 0xFF, x)):
        await s.slot(serialbreak.pair(s.p, n, before, x))
    await s.send([x])
    await s.drain(1)
    await s.slot(serialbreak.pair(s.p, 0, a, a))
    await s.slot(serialbreak.pair(s.p, 1, y, x))
    await s.slot(serialbreak.pair(s.p, 2, c, x))
    # 1a 2a* 3a* 4z 5x 6c 7x*->y 8x* 9z
    s.sender([a, a, a, z, x, c, x, x, z])
    want = [x, a, a, a, z, x, c, y, x, z]
    for index in (2, 3, 7, 8):
        places = await s.stop(index)
        if index == 7:
            await s.edit(places[0], y)
        await s.go()
    await s.drain(10)
    assert s.got == want
    # c now, x after 60 byte times: still a pair. Changed to z, (c, x) is over.
    await s.send([c])
    await s.b.wait(600 * s.bit)
    s.sender([x])
    places = await s.stop(11)
    await s.edit(places[0], c)
    await s.go()
    await s.drain(12)
    s.sender([x, x])
    await s.stop(12)
    await s.go()
    await s.drain(14)
    assert s.got == want + [c, c, x, x]


@cocotb.test()
async def cross_uart_break_step_and_empty(dut):
    """`every_byte` is a single step on the wire, `empty` written during a
    stop ends it [R]. Four slots at once. A byte changed to one that another
    slot looks for goes out with no second stop, because the host resumed the
    line there."""
    s = await Rig(dut, BAUD).begin()
    r = rng('uart_break step')
    v = r.sample(range(256), 12)
    s.sender(v[:5], speed=1.02)
    await s.slot(serialbreak.every_byte(s.p, 3))
    # The slot may arrive during any of the first bytes.
    assert await s.b.until(IRQ, 1, timeout=3 * 11 * s.bit) is not None
    await s.b.wait(s.bit)
    first = len(s.got)
    for index in range(first, 4):
        await s.stop(index, timeout=2 * 11 * s.bit)
        await s.go()
    await s.stop(4)
    await s.slot(serialbreak.empty(s.p, 3))
    await s.go()
    await s.drain(5)
    # Four slots, one byte each, and one change to a byte of another slot.
    await s.slot(serialbreak.value(s.p, 0, v[5]))
    await s.slot(serialbreak.pair(s.p, 1, v[5], v[6]))
    await s.slot(serialbreak.value(s.p, 2, v[7]))
    await s.slot(serialbreak.pair(s.p, 3, v[8], v[9]))
    s.sender([v[5], v[6], v[8], v[7], v[8], v[9], v[10], v[9], v[11]])
    want = v[:5] + [v[5], v[6], v[8], v[5], v[8], v[9], v[10], v[9], v[11]]
    for index in (5, 6, 8, 10):
        places = await s.stop(index)
        if index == 8:
            await s.edit(places[0], v[5])
        await s.go()
    await s.drain(len(want))
    assert s.got == want


@cocotb.test()
async def cross_uart_break_change_live(dut):
    """The host writes the slots while the line runs [R]. No old and no new
    breakpoint matches this traffic, so the line never stops, whatever is
    half written. The bytes would match a mix of two breakpoints: (a, d) and
    (c, b). Then a breakpoint set during traffic stops the line."""
    s = await Rig(dut, BAUD).begin()
    r = rng('uart_break live')
    a, b, c, d, n, v, w = r.sample(range(256), 7)
    data = [a, d, c, b, n] * 14
    sender = s.sender(data, speed=1.02)
    p = s.p
    kinds = [lambda k: serialbreak.pair(p, k, a, b), lambda k: serialbreak.pair(p, k, c, d),
             lambda k: serialbreak.value(p, k, v), lambda k: serialbreak.empty(p, k)]
    changes = 0
    while not sender.done():
        assert not s.b.pin(IRQ), 'false stop after %d changes at byte %d' % (
            changes, len(s.got))
        await s.slot(r.choice(kinds)(r.randrange(4)))
        changes += 1
        await s.b.wait(r.uniform(0, 12))
    await s.drain(len(data))
    assert s.got == data and changes > 15
    tail = [n] * 10 + [w, n]
    s.sender(tail)
    await s.slot(serialbreak.value(p, 1, w))
    places = await s.stop(len(data) + 10)
    await s.edit(places[0], v)          # a slot may hold v, but the host resumed here
    await s.go()
    await s.drain(len(data) + 12)
    assert s.got == data + [n] * 10 + [v, n]


@cocotb.test()
async def cross_uart_break_long_stop(dut):
    """A stop of 2.5 ms under a sender 2 % fast that sends 16 more bytes after
    CTS goes high [R]. 20 places are free at that time [R], nothing is lost,
    CTS comes back, and bytes on both sides of the ring's wrap change."""
    s = await Rig(dut, BAUD).begin()
    r = rng('uart_break long')
    v = r.randrange(256)
    data = [r.choice([x for x in range(256) if x != v]) for _ in range(130)]
    at = r.randrange(20, 34)
    data[at] = v
    want = list(data)
    await s.slot(serialbreak.value(s.p, 2, v))
    sender = s.sender(data, speed=1.02, after=16)
    assert await s.b.until(IRQ, 1, timeout=40 * 11 * s.bit) is not None
    stopped = s.b.us()
    assert await s.b.until(CTS, 1, timeout=60 * 11 * s.bit) is not None, 'CTS stays at go'
    waiting = len(s.sent) - at
    assert waiting <= 64 - 20 + 1, '%d bytes wait when CTS goes high' % waiting
    await s.b.wait(stopped + 2500 - s.b.us())
    assert s.held_by_cts == 1 and not sender.done()
    places = await s.stop(at)
    dut._log.info('CTS high with %d waiting, %d at the end' % (waiting, len(places)))
    wrap = runs(places)
    assert len(wrap) == 2
    for k in (0, 1, len(wrap[0]) - 1, len(wrap[0]), len(places) - 1):
        want[at + k] = data[at + k] ^ 0xFF if data[at + k] ^ 0xFF != v else 0x3C ^ v
        await s.edit(places[k], want[at + k])
    await s.go()
    await s.drain(len(data), timeout=120 * 11 * s.bit)
    assert s.got == want
    assert not s.b.pin(CTS)


async def raise_rts(s, index, bits):
    """RTS goes high `bits` bits after the start of byte `index`."""
    end = s.b.us() + (index - s.begun + 3) * 11 * s.bit
    while s.begun <= index:
        assert s.b.us() < end, 'byte %d never starts' % index
        await s.b.wait(0.05 * s.bit)
    await s.b.wait(bits * s.bit)
    s.b.drive(RTS, 1)


@cocotb.test()
async def cross_uart_break_rts(dut):
    """[TI] 7.3, notes 2 and 3 of figure 7-2: when RTS of the receiver goes
    high before the middle of the stop bit, that byte ends and no next one
    starts until RTS is low again. A short pulse that ends inside the byte
    changes nothing."""
    s = await Rig(dut, BAUD).begin()
    r = rng('uart_break rts')
    data = [r.randrange(256) for _ in range(30)]
    s.sender(data, speed=1.02)
    index = 2
    for bits in (0.5, r.uniform(1, 9), 9.4):
        await raise_rts(s, index, bits)
        await s.b.wait(30 * s.bit)
        assert len(s.got) == index + 1, 'RTS high at bit %.1f of byte %d, but %d came' % (
            bits, index, len(s.got))
        s.b.drive(RTS, 0)
        waited = await s.b.until(LINE, 0, timeout=3 * s.bit)
        assert waited is not None, 'does not go on after RTS'
        index += 4
    # Pulses of 0.3 to 3 bits that end before the stop bit.
    for _ in range(3):
        await raise_rts(s, s.begun + 1, r.uniform(0.5, 4))
        await s.b.wait(r.uniform(0.3, 3) * s.bit)
        s.b.drive(RTS, 0)
    await s.drain(len(data))
    assert s.got == data


@cocotb.test()
async def cross_uart_break_rts_at_stop(dut):
    """RTS is high when the stop comes and when the host resumes. The changed
    byte waits until RTS is low [TI 7.3]. Meanwhile the sender fills the ring,
    CTS stops it, 16 more bytes come [R], and nothing is lost."""
    s = await Rig(dut, BAUD).begin()
    r = rng('uart_break rts stop')
    v = r.randrange(256)
    data = [r.choice([x for x in range(256) if x != v]) for _ in range(90)]
    data[3] = v
    want = list(data)
    await s.slot(serialbreak.value(s.p, 0, v))
    s.sender(data, speed=1.02, after=16)
    await raise_rts(s, 2, 5)
    await s.b.wait(40 * s.bit)
    if not s.b.pin(IRQ):                # it may look at RTS first
        dut._log.info('the stop waits for RTS')
        s.b.drive(RTS, 0)
    places = await s.stop(3)
    s.b.drive(RTS, 1)
    want[3], want[4] = data[3] ^ 0x81, data[4] ^ 0xFF
    if want[4] == v:
        want[4] = v ^ 1
    await s.edit(places[0], want[3])
    await s.edit(places[1], want[4])
    await s.go()
    assert await s.b.until(CTS, 1, timeout=70 * 11 * s.bit) is not None, 'CTS stays at go'
    await s.b.wait(20 * 10 * s.bit)
    assert s.held_by_cts == 1
    assert len(s.got) == 3 and s.b.pin(LINE), 'a byte went out with RTS high'
    s.b.drive(RTS, 0)
    await s.drain(len(data))
    assert s.got == want


@cocotb.test()
async def cross_uart_break_line_break(dut):
    """[R] a break reaches the other side as a zero byte, [TI] line status
    register, bit 4: as one zero byte, however long it is. The next byte
    after the line was high for one bit is right."""
    s = await Rig(dut, BAUD).begin()
    r = rng('uart_break break')
    want = []
    for length in (10.5, 14, 23, 60):
        s.b.drive(FROM_SENDER, 0)
        await s.b.wait(length * s.bit)
        s.b.drive(FROM_SENDER, 1)
        await s.b.wait(s.bit)
        good = [r.randrange(256) for _ in range(2)]
        await s.send(good, speed=1.02)
        want += [0] + good
        await s.b.wait(25 * s.bit)
        assert s.got == want, 'break of %.1f bits: %s, not %s' % (
            length, bytes(s.got).hex(' '), bytes(want).hex(' '))
    s.electrical()


@cocotb.test()
async def cross_uart_break_framing_error(dut):
    """[TI] line status register, bit 3: after a byte with a low stop bit the
    receiver finds the next start bit. The line is high for one bit before
    it."""
    s = await Rig(dut, BAUD).begin()
    r = rng('uart_break framing')
    for _ in range(3):
        bad, good = r.randrange(256), [r.randrange(256) for _ in range(3)]
        count = len(s.got)
        await s.byte(bad, stop=0)
        await s.b.wait(s.bit)
        await s.send(good, speed=1.02)
        await s.b.wait(25 * s.bit)
        assert s.got[-3:] == good and len(s.got) - count in (3, 4), (
            bad, bytes(good).hex(' '), bytes(s.got[count:]).hex(' '))
    s.electrical()


@cocotb.test(expect_fail=True)
async def cross_uart_break_glitch(dut):
    """[TI] features, false start bit detection, and [SAM]: a low pulse of a
    quarter of a bit on the resting line is not a start bit. The program takes
    it for one and sends 0xFF to the receiver, a byte that nobody sent. A real
    byte that starts 3 bits after the pulse is lost in it: 0x35 0x41 becomes
    0xAB 0x0A 0xFF. The README does not name this as a limit. The same fault
    in the Modbus receiver was FV-16."""
    s = await Rig(dut, BAUD).begin()
    await s.b.wait(rng('uart_break glitch').uniform(2, 4) * s.bit)
    s.b.drive(FROM_SENDER, 0)
    await s.b.wait(0.25 * s.bit)
    s.b.drive(FROM_SENDER, 1)
    await s.b.wait(25 * s.bit)
    assert s.got == [], 'the pulse became %s' % bytes(s.got).hex(' ')


@cocotb.test()
async def cross_uart_break_fastest(dut):
    """The limit of the README, 468,750 baud: values at the limits, back to
    back, 2 % fast, two breakpoints and a change."""
    s = await Rig(dut, 468750).begin(rx_speed=1.01)
    r = rng('uart_break fastest')
    data = LIMITS + r.sample(LIMITS, 8)
    data += [0x42] + LIMITS + [0x42, 0x24]
    await s.slot(serialbreak.value(s.p, 0, 0x42))
    await s.slot(serialbreak.pair(s.p, 3, 0x42, 0x24))
    s.sender(data, speed=1.02)
    want = list(data)
    for index, value in ((16, 0x00), (25, 0x42), (26, 0xFF)):
        places = await s.stop(index)
        want[index] = value
        await s.edit(places[0], value)
        await s.go()
    await s.drain(len(data))
    assert s.got == want


@cocotb.test()
async def cross_uart_break_slow(dut):
    """9600 baud: a byte 2 % fast, then one 2 % slow. The second one stops and
    changes."""
    s = await Rig(dut, 9600).begin(rx_speed=0.99)
    r = rng('uart_break slow')
    a, x, y = r.sample(range(256), 3)
    await s.slot(serialbreak.pair(s.p, 1, a, x))
    await s.send([a], speed=1.02)
    s.sender([x], speed=0.98)
    places = await s.stop(1)
    await s.edit(places[0], y)
    await s.go()
    end = s.b.us() + 12 * s.bit
    while len(s.got) < 2:
        assert s.b.us() < end, 'the second byte does not come'
        await s.b.wait(0.2 * s.bit)
    s.electrical()
    assert s.got == [a, y]


@cocotb.test()
async def cross_uart_break_mix(dut):
    """Random bytes of a small set, random breakpoints that change at stops,
    random changes of waiting bytes, a sender 2 % off that stops late and RTS
    pulses. A model written from the README predicts each stop."""
    s = await Rig(dut, BAUD).begin(rx_speed=1.01)
    r = rng('uart_break mix')
    letters = [0x00, 0xFF] + r.sample(range(1, 255), 3)
    data = [r.choice(letters) for _ in range(45)]
    slots = {}

    async def new_slot():
        n, kind = r.randrange(4), r.choice(('pair', 'pair', 'value', 'empty'))
        x, y = r.choice(letters), r.choice(letters)
        slots[n] = (kind, x, y)
        await s.slot(serialbreak.pair(s.p, n, x, y) if kind == 'pair' else
                     serialbreak.value(s.p, n, y) if kind == 'value' else
                     serialbreak.empty(s.p, n))

    def matches(before, byte):
        return any(byte == y and (kind == 'value' or kind == 'pair' and before == x)
                   for kind, x, y in slots.values())

    async def pulses():
        while True:
            await s.b.wait(r.uniform(5, 60) * s.bit)
            s.b.drive(RTS, 1)
            await s.b.wait(r.uniform(0.2, 25) * s.bit)
            s.b.drive(RTS, 0)

    for _ in range(3):
        await new_slot()
    want = list(data)
    s.sender(data, speed=r.choice((0.98, 1.02)), after=r.choice((0, 16)))
    noise = cocotb.start_soon(pulses())
    stops, index = 0, 0
    while index < len(data):
        if not matches(want[index - 1] if index else None, want[index]):
            index += 1
            continue
        places = await s.stop(index)
        for k in r.sample(range(len(places)), min(len(places), r.randrange(3))):
            want[index + k] = r.choice(letters)
            s.sent[index + k] = want[index + k]     # so the next stop reads it back
            await s.edit(places[k], want[index + k])
        stops += 1
        for _ in range(r.randrange(2)):
            await new_slot()
        if stops == 7:
            for n in range(4):
                slots[n] = ('empty', 0, 0)
                await s.slot(serialbreak.empty(s.p, n))
        await s.go()
        index += 1
    noise.cancel()
    s.b.drive(RTS, 0)
    await s.drain(len(data), timeout=len(data) * 11 * s.bit)
    dut._log.info('%d stops' % stops)
    assert s.got == want
