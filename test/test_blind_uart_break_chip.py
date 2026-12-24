"""Blind test of programs/uart_break through the chip's pins.

Written by a tester who has not opened uart_break.cham, its other tests or its
demo. Read: the program's README, isa.md, host-interface.md,
adding-a-protocol.md, serialbreak.py, wirebreak.py, host.py, asm.py, sim.py,
parts of model.py, test.py, tb.v and the start of test_host_chip.py.

The reference is the same traffic on a direct wire. The sender drives edges in
real time with its own clock. Every edge on the sender's line (the wire) and
on the chip's output is recorded. One receiver, written from general UART
knowledge, reads both: it waits for a fall, checks the start bit in its middle,
samples each bit in its middle with its own clock, and reports a low stop bit
as a framing error, or as a break if all bits were low. It then waits for a
high line.

Expectations, written before the first run:
- The receiver behind the chip gets the bytes of the direct wire, in order,
  with good stop bits, except for the host's edits. A break is one zero byte.
- A stop comes before each byte that matches a slot, and nowhere else. The
  byte before it for `pair` is the one the receiver got, so after an edit.
  The first byte after the start has no byte before it (see below).
- During a stop the line is high and has no edge. The ring holds the byte at
  the stop and all that came since.
- With flow control nothing is lost, also if 16 more bytes come. Without it 63
  bytes fit in a stop.
- No byte starts while the receiver's RTS is high, one bit time of delay
  allowed.
- A byte with a low stop bit is a framing error on the wire. The program can
  not pass the error on, so the byte or nothing may come. The bytes after an
  idle line must be right.

Changed after the program was opened, by the session that made the fix for
set_while_paused: the first byte counts as the start of a line (the tester
expected no stop there), bytes may start every 10.0 bits (the README said
10.1), and slots_in_pauses is new. The README now says the first two.

The scenarios use a small `World` interface, so a script can also run them on
the golden model. BLIND_SEED sets the seed.
"""

import bisect
import os
import random

import cocotb
from cocotb.triggers import Timer, ValueChange

from test import reset, ROOT, CLOCK_PS
from chameleon import asm, host, serialbreak

PROGRAM = os.path.join(ROOT, 'programs', 'uart_break', 'uart_break.cham')
SEED = int(os.environ.get('BLIND_SEED', '1'))
RING = 64


# ------------------------------------------------------------------ the wire

class Line:
    """Edges of one wire: times in ps and levels. Idle is high."""

    def __init__(self):
        self.times, self.levels = [], []

    def put(self, t, level):
        if level != (self.levels[-1] if self.levels else 1):
            self.times.append(t)
            self.levels.append(level)

    def at(self, t):
        k = bisect.bisect_right(self.times, t) - 1
        return self.levels[k] if k >= 0 else 1

    def next(self, t, level):
        """The first time >= t at which the line is or goes to `level`."""
        if self.at(t) == level:
            return t
        for k in range(bisect.bisect_right(self.times, t), len(self.times)):
            if self.levels[k] == level:
                return self.times[k]
        return None

    def fall(self, t):
        """The first falling edge at or after t, with the line high before."""
        t = self.next(t, 1)
        return None if t is None else self.next(t, 0)

    def edges(self, t0, t1):
        return [t for t in self.times if t0 < t <= t1]


def receive(line, bit, until, since=0):
    """A UART receiver: [(time of the start edge, byte, 'ok' | 'fe' | 'brk')]."""
    got, t = [], since
    while True:
        t = line.fall(t)
        if t is None or t + 9.5 * bit > until:
            return got
        if line.at(t + 0.5 * bit):          # too short for a start bit
            t += 0.5 * bit
            continue
        byte = sum(line.at(t + (1.5 + k) * bit) << k for k in range(8))
        good = line.at(t + 9.5 * bit)
        got.append((t, byte, 'ok' if good else 'fe' if byte else 'brk'))
        t += 9.5 * bit


# ------------------------------------------------------------------ the chip

class CocotbWorld:
    """Time, pins and host of the chip in the Verilog simulator."""

    def __init__(self, dut):
        self.dut = dut
        self.din, self.dout, self.rts, self.cts = Line(), Line(), Line(), Line()

    async def begin(self, prog, words):
        self.spi = await reset(self.dut)
        self.spi._pin(0, 1)
        for addr, data in words:
            await self.write(addr, data)
        await self.sleep(1_000_000)
        self.cts.put(0, 0)
        self.start(self.watch())

    async def watch(self):
        while True:
            out = self.dut.uo_out.value     # MISO can be X: memory not yet written
            self.dout.put(self.now(), int(out[0]))
            self.cts.put(self.now(), int(out[1]))
            await ValueChange(self.dut.uo_out)

    def now(self):
        return round(cocotb.simtime.get_sim_time('ps'))

    async def sleep(self, ps):
        if ps >= 1:
            await Timer(round(ps), 'ps')

    def start(self, coro):
        return cocotb.start_soon(coro)

    def pin(self, k, level):
        (self.din if k == 0 else self.rts).put(self.now(), level)
        self.spi._pin(k, level)

    def irq(self):
        return int(self.dut.uo_out.value[6])

    async def write(self, addr, words):
        await self.spi.write(addr, words)

    async def read(self, addr, count=1):
        return await self.spi.read(addr, count)


class Sender:
    """A UART transmitter with its own clock. `extra` is how many more bytes
    it sends after CTS went high; None means no flow control."""

    def __init__(self, w, baud, extra=0):
        self.w, self.bit, self.extra = w, 1e12 / baud, extra
        self.t, self.over = 0, 0
        self.ends = []              # when the stop bit of each byte ended

    async def level(self, value, bits):
        self.w.pin(0, value)
        self.t += bits * self.bit
        await self.w.sleep(self.t - self.w.now())

    async def idle(self, bits):
        self.t = max(self.t, self.w.now())
        await self.level(1, bits)

    async def low(self, bits):
        self.t = max(self.t, self.w.now())
        await self.level(0, bits)
        self.w.pin(0, 1)

    async def byte(self, value, stop=1):
        if self.extra is not None:
            if self.w.cts.at(self.w.now()):
                self.over += 1
                while self.over > self.extra and self.w.cts.at(self.w.now()):
                    await self.w.sleep(self.bit / 8)
            if not self.w.cts.at(self.w.now()):
                self.over = 0
        self.t = max(self.t, self.w.now())
        await self.level(0, 1)
        for k in range(8):
            await self.level(value >> k & 1, 1)
        await self.level(stop, 1)
        self.w.pin(0, 1)
        self.ends.append(self.w.now())

    async def send(self, data, gap=None):
        for value in data:
            if gap:
                bits = gap()
                if bits:
                    await self.idle(bits)
            await self.byte(value)


class Session:
    """The chip with the program, one sender, and a host that predicts every
    stop. `content` is what the receiver must get."""

    def __init__(self, w, rng, baud, error=0.0, extra=0, engines=None):
        self.w, self.rng, self.baud = w, rng, baud
        self.bit = 1e12 / baud
        self.sender = Sender(w, baud * (1 + error), extra)
        self.engines = engines or tuple(rng.sample(range(4), 2))
        self.prog = asm.assemble_file(PROGRAM)[0]
        self.slots = [None] * 4     # what the host believes is set
        self.content = []
        self.done = 0               # bytes before this index have left or may leave
        self.stops, self.places, self.most = [], set(), 0

    async def begin(self, slots=()):
        rx, tx = self.engines
        crx, ctx = serialbreak.configs(self.prog, self.baud)
        words = [(self.prog.base, self.prog.words),
                 (host.xbar_in_addr(rx), [host.input_selects([host.in_pin_ui(0)])]),
                 (host.xbar_in_addr(tx), [host.input_selects([host.in_pin_ui(1)])]),
                 (host.xbar_out_addr(0), [host.route(host.src_engine(tx, 0))]),
                 (host.xbar_out_addr(1), [host.route(host.src_engine(tx, 1))]),
                 (host.global_addr(host.G_IRQ_MASK), [1 << tx]),
                 (host.engine_addr(rx, host.CFG0), crx),
                 (host.engine_addr(tx, host.CFG0), ctx)]
        for slot in range(4):
            what = slots[slot] if slot < len(slots) else None
            self.slots[slot] = what
            words.append(self.slot_words(slot, what))
        words += [(host.engine_addr(e, host.CONTROL), [host.CTRL_START]) for e in (tx, rx)]
        await self.w.begin(self.prog, words)
        await self.w.sleep(4 * self.bit)
        self.t0 = self.w.now()

    # breakpoints: None, ('value', b), ('pair', a, b) or ('every',)
    def slot_words(self, slot, what):
        if what is None:
            return serialbreak.empty(self.prog, slot)
        if what[0] == 'value':
            return serialbreak.value(self.prog, slot, what[1])
        if what[0] == 'pair':
            return serialbreak.pair(self.prog, slot, what[1], what[2])
        return serialbreak.every_byte(self.prog, slot)

    async def set(self, slot, what):
        for addr, words in serialbreak.writes(*self.slot_words(slot, what)):
            await self.w.write(addr, words)
        self.slots[slot] = what

    def matches(self, i):
        for what in self.slots:
            if what is None:
                continue
            if (what[0] == 'every' or what[0] == 'value' and what[1] == self.content[i]
                    or what[0] == 'pair'
                    and what[1:] == (self.content[i - 1] if i else 10, self.content[i])):
                return True
        return False

    def next_stop(self):
        return next((i for i in range(self.done, len(self.content)) if self.matches(i)), None)

    async def word(self, label):
        return (await self.w.read(self.prog.labels[label]))[0]

    async def queue(self):
        """(tail, addresses, bytes) of what waits."""
        labels = self.prog.labels
        if labels['tail'] == labels['head'] + 1:
            head, tail = await self.w.read(labels['head'], 2)
        else:
            head, tail = await self.word('head'), await self.word('tail')
        where = serialbreak.waiting(self.prog, head, tail)
        data, k = [], 0
        while k < len(where):
            n = 1
            while k + n < len(where) and where[k + n] == where[k] + n:
                n += 1
            data += await self.w.read(where[k], n)
            k += n
        return tail, where, data

    async def wait_irq(self, bytes_=80):
        end = self.w.now() + bytes_ * 10 * self.bit
        while not self.w.irq():
            assert self.w.now() < end, (
                f'no stop, expected before byte {self.next_stop()}, receiver has {len(self.got())}')
            await self.w.sleep(min(self.bit / 16, 1_000_000))

    def got(self, error=0.0):
        return receive(self.w.dout, self.bit / (1 + error), self.w.now(), self.t0)

    async def at_stop(self, look=True, bytes_=80):
        """Wait for a stop and check it. Returns (index, addresses)."""
        i = self.next_stop()
        assert i is not None, 'the test expects a stop that no slot asks for'
        await self.wait_irq(bytes_)
        self.t_stop = self.w.now()
        self.i = i
        self.stops.append(i)
        where = []
        if look:
            await self.w.sleep(1.2 * self.bit)
            count = len(self.got())
            assert count == i, f'stopped after {count} bytes, expected before byte {i}'
            before = self.w.now()
            tail, where, data = await self.queue()
            after = self.w.now()
            self.places.add(tail % RING)
            least = sum(t + self.bit < before for t in self.sender.ends) - i
            most = sum(t - 0.7 * self.bit < after for t in self.sender.ends) + 1 - i
            assert least <= len(data) <= most, f'{len(data)} wait, not {least} to {most}'
            assert data == self.content[i:i + len(data)], (
                f'stop {i}: {data} wait, expected {self.content[i:i + len(data)]}')
            assert len(data) > 0, 'no byte at the stop'
            self.most = max(self.most, len(data))
        return i, where

    async def edit(self, where, k, value):
        """Change the k-th waiting byte."""
        await self.w.write(where[k], [value])
        self.content[self.i + k] = value

    async def resume(self, quiet=True):
        if quiet:
            assert self.w.dout.at(self.t_stop) == 1, 'the line is low at the stop'
            edges = self.w.dout.edges(self.t_stop, self.w.now())
            assert not edges, f'{len(edges)} edges on the line during the stop'
        await self.w.write(host.engine_addr(self.engines[1], host.CONTROL),
                           [host.CTRL_STICKY_CLEAR])
        self.done = self.i + 1
        await self.w.write(self.prog.labels['hold'], [0])

    async def through(self):
        """Resume at every stop until none is left."""
        while self.next_stop() is not None:
            await self.at_stop()
            await self.resume()

    async def drained(self):
        """Wait until every byte of `content` is out and check the lines."""
        end = self.w.now() + (len(self.content) + 6) * 11 * self.bit
        while len(self.got()) < len(self.content) and self.w.now() < end and not self.w.irq():
            await self.w.sleep(3 * self.bit)
        await self.w.sleep(24 * self.bit)
        assert not self.w.irq(), f'a stop that no slot asks for, after {len(self.got())} bytes'
        self.done = len(self.content)
        for error in (0, 0.02, -0.02):
            got = self.got(error)
            bad = [(k, g[2]) for k, g in enumerate(got) if g[2] != 'ok']
            assert not bad, f'receiver {error:+}: errors {bad}'
            data = [g[1] for g in got]
            assert data == self.content, f'receiver {error:+}:\n{data} not\n{self.content}'
        self.check_flow()

    def check_flow(self):
        """No byte starts while RTS is high, but for one bit of delay."""
        rts = self.w.rts
        for t, _, _ in self.got():
            k = bisect.bisect_right(rts.times, t) - 1
            if k >= 0 and rts.levels[k]:
                late = (t - rts.times[k]) / self.bit
                assert late <= 1, f'a byte starts {late:.2f} bits after RTS went high'

    def wire(self, error=0.0):
        """What the same receiver reads on the direct wire."""
        return receive(self.w.din, self.bit / (1 + error), self.w.now(), 0)

    def check_wire(self):
        data = [g[1] for g in self.wire() if g[2] == 'ok']
        assert data == self.content, 'the direct wire disagrees with the test itself'


def random_bytes(rng, n):
    return [rng.choice((rng.randrange(256), rng.randrange(256), 0, 255, 0x55, 0x80, 1))
            for _ in range(n)]


# --------------------------------------------------------------- 1, 2: clocks

async def clocks(w, rng, baud, error, count):
    """Back-to-back bytes with the sender's clock off."""
    s = Session(w, rng, baud, error)
    await s.begin()
    s.content = [0x55, 0x00, 0xFF, 0xAA, 0x7F, 0x80][:count] + random_bytes(rng, max(0, count - 6))
    await s.sender.send(s.content)
    await s.drained()
    s.check_wire()


async def gaps(w, rng):
    """Back-to-back bytes, fractions of a bit and long rests, mixed."""
    s = Session(w, rng, 460_800, rng.choice((-0.02, 0.02)))
    await s.begin()
    s.content = random_bytes(rng, 45)
    await s.sender.send(s.content, lambda: rng.choice((0, 0, 0, rng.random(), 3 * rng.random(),
                                                       rng.randrange(10, 60))))
    await s.drained()
    s.check_wire()


async def spacing(w, rng, full):
    """README: with bytes waiting, one starts every 10.0 to 10.4 bits."""
    s = Session(w, rng, 460_800, 0.0)
    slots = [('value', 0xEE), None, None, None]
    await s.begin(slots)
    s.content = [0xEE] + [rng.randrange(0xE0) for _ in range(40)]
    task = s.sender.send(s.content)
    w.start(task)
    await s.at_stop()
    await w.sleep(300 * s.bit)
    for slot in range(4):
        await s.set(slot, ('value', 0xF0 + slot) if full else None)
    await s.resume()
    await s.drained()
    starts = [g[0] for g in s.got()][1:28]
    steps = [(b - a) / s.bit for a, b in zip(starts, starts[1:])]
    w.note(f'four slots {full}: {min(steps):.3f} to {max(steps):.3f} bits from start to start')
    assert min(steps) > 9.95 and max(steps) < 10.45, f'{min(steps):.3f} to {max(steps):.3f}'


# ------------------------------------------------------- 3, 4, 5: a dirty line

async def breaks(w, rng, stop=False):
    """Breaks of several lengths, each followed by a high line and good bytes.
    One break is one zero byte."""
    s = Session(w, rng, 460_800, rng.choice((-0.02, 0, 0.02)))
    await s.begin([('value', 0xE1)])
    if stop:
        s.content = [0xE1]
        await s.sender.send([0xE1])
    data = [0x00 if k % 3 == 0 else rng.randrange(1, 0xE0) for k in range(30)]
    s.content += data
    index = len(s.content) - 30
    async def play():
        k = 0
        for length in (10, 10.6, 11, 15, 19.3, 20, 21, 31, 100, 10 + 40 * rng.random()):
            await s.sender.low(length)
            await s.sender.idle(rng.choice((1, 1.5, 2, 12)))
            s.sender.ends.append(w.now())
            for b in s.content[index + k + 1:index + k + 3]:
                await s.sender.byte(b)
            k += 3
    await play()
    if stop:
        await s.at_stop()
        await s.resume()
    await s.drained()
    kinds = [g[2] for g in s.wire()]
    assert kinds.count('brk') >= 9, 'the wire had no breaks'


async def no_stop_bit(w, rng, idle):
    """A byte whose stop bit is low, then `idle` bits of high line, then good
    bytes. The good bytes must be right if the wire's receiver has them right."""
    s = Session(w, rng, 460_800, rng.choice((-0.02, 0, 0.02)))
    await s.begin()
    for _ in range(6):
        s.content = [rng.randrange(256) for _ in range(3)]
        first = rng.randrange(1, 256)
        n = len(s.got())
        t = w.now()
        await s.sender.byte(first, stop=0)
        if idle:
            await s.sender.idle(idle)
        await s.sender.send(s.content)
        await w.sleep(45 * s.bit)
        wire = [g for g in s.wire() if g[0] >= t - 1]
        out = s.got()[n:]
        w.note(f'wire {[(hex(g[1]), g[2]) for g in wire]} chip {[(hex(g[1]), g[2]) for g in out]}')
        assert all(g[2] == 'ok' for g in out), 'a framing error behind the chip'
        good = [g[1] for g in wire]
        assert good == [first] + s.content and wire[0][2] == 'fe', 'the wire is not as planned'
        assert [g[1] for g in out] in ([first] + s.content, s.content), 'bytes after the error'


async def glitches(w, rng):
    """Low pulses under half a bit, on an idle line and before a start bit.
    The start comes at least 0.75 bits after the start of the pulse."""
    s = Session(w, rng, 460_800, rng.choice((-0.02, 0, 0.02)))
    await s.begin()
    unit = s.bit / s.sender.bit         # the limit counts the chip's bits
    widths = [0.02, 0.1, 0.25, 0.35, 0.42, 0.46, 0.48]
    for k in range(26):
        width = unit * rng.choice(widths + [0.48 * rng.random()])
        await s.sender.low(width)
        if k % 3:
            await s.sender.idle(rng.choice((0.75 - width, 1, 1.3, 2, 9)))
            s.content.append(rng.choice((0, 255, rng.randrange(256))))
            await s.sender.byte(s.content[-1])
        await s.sender.idle(rng.choice((0.02, 0.5, 1, 11)) + (0 if k % 3 else 1))
    await s.drained()
    s.check_wire()


async def bad_and_good(w, rng):
    """Breaks, low stop bits and glitches while the line is stopped."""
    s = Session(w, rng, 460_800)
    await s.begin([('value', 0x11)])
    s.content = [0x11, 0x00, 0x22, 0x33, 0x00, 0x44]
    await s.sender.send([0x11])
    await s.at_stop()
    await s.sender.low(35)
    s.sender.ends.append(w.now())
    await s.sender.idle(2)
    await s.sender.byte(0x22)
    await s.sender.low(0.4)
    await s.sender.idle(3)
    await s.sender.byte(0x33)
    await s.sender.low(200)
    s.sender.ends.append(w.now())
    await s.sender.idle(1)
    await s.sender.byte(0x44)
    await w.sleep(3 * s.bit)
    _, _, data = await s.queue()
    assert data == s.content, f'{data} wait'
    await s.resume()
    await s.drained()


# ------------------------------------------------------------------ 6: the ring

async def ring_edges(w, rng):
    """Stops at the first and last place of the ring, with waiting bytes that
    wrap, and an edit of every waiting byte."""
    s = Session(w, rng, 460_800, 0.0)
    await s.begin()
    s.content = [rng.randrange(0xF0) for _ in range(100)]
    marks = [0, 62, 63, 64]
    for m in marks:
        s.content[m] = 0xF5
    await s.set(rng.randrange(4), ('value', 0xF5))
    w.start(s.sender.send(list(s.content), lambda: rng.choice((0, 0, 1, 4))))
    for m in marks:
        i, _ = await s.at_stop()
        assert i == m
        await w.sleep(10 * s.bit * rng.choice((2, 5, 20)))
        _, where, data = await s.queue()
        assert data == s.content[i:i + len(data)]
        for k in range(len(where)):
            if s.content[i + k] != 0xF5 or k == 0:
                await s.edit(where, k, rng.randrange(0xF0))
        await s.resume()
    await s.drained()
    assert {0, 62, 63} <= s.places, f'stops only at the places {sorted(s.places)}'


# ------------------------------------------------------------ 7: breakpoints

async def pairs(w, rng):
    """Pairs, also ones whose first byte was edited, and a match on the byte
    right after a resume."""
    s = Session(w, rng, 460_800)
    await s.begin([('pair', 10, 0x72), ('pair', 0x72, 0x72), ('value', 0x40), ('pair', 0, 0)])
    s.content = [0x20, 0x72, 0x72, 0x72, 10, 0x72, 0x72, 0x31, 0x72, 0x40, 0x72, 0x40, 0x40, 10, 10,
                 0x72, 0, 0, 0, 1, 0, 0x72, 10, 0x40, 0x72, 0x20, 0x21]
    w.start(s.sender.send(list(s.content)))
    edits = {9: 10,             # 0x40 -> 10: the 0x72 after it now follows a 10
             2: 0x33}           # the 0x72 after it no longer follows a 0x72
    while s.next_stop() is not None:
        i, where = await s.at_stop()
        if i in edits:
            await s.edit(where, 0, edits[i])
        await s.resume()
    await s.drained()
    assert 10 in s.stops and 3 not in s.stops


async def first_pair(w, rng, before):
    """The first byte after the start counts as the start of a line."""
    s = Session(w, rng, 460_800)
    await s.begin([('pair', before, 0x41)])
    s.content = [0x41, 0x42, before, 0x41]
    await s.sender.send(s.content)
    await s.through()
    await s.drained()


async def edit_to_match(w, rng):
    """A waiting byte edited to a value with a breakpoint stops the line. One
    edited away from it does not."""
    s = Session(w, rng, 460_800)
    await s.begin([('value', 0x50), None, ('pair', 0x51, 0x52)])
    s.content = [0x50, 1, 2, 0x50, 4, 5, 6, 7, 8]
    await s.sender.send(s.content)
    _, where = await s.at_stop()
    for k, v in ((0, 0x50), (2, 0x50), (3, 3), (5, 0x51), (6, 0x52)):
        await s.edit(where, k, v)
    await s.resume()
    assert s.next_stop() == 2
    await s.through()
    await s.drained()
    assert s.stops == [0, 2, 6], s.stops


async def set_in_traffic(w, rng):
    """Slots set and removed while bytes pass. Each new breakpoint is for a
    byte that comes later, each removed one is for a byte that came before or
    comes later. Slots that match nothing change all the time."""
    s = Session(w, rng, 460_800, rng.choice((-0.02, 0.0)))
    await s.begin()
    n = 110
    s.content = [rng.randrange(0x80) for _ in range(n)]
    marks = {30: 0x90, 55: 0x91, 80: 0x92, 95: 0x93}
    for m, v in marks.items():
        s.content[m] = v
    w.start(s.sender.send(list(s.content)))
    order = rng.sample(range(4), 4)
    async def noise(slot, times):
        for _ in range(times):
            v = rng.randrange(0xA0, 0x100)
            await s.set(slot, rng.choice((None, ('value', v), ('pair', v, rng.randrange(256)))))
    for (m, v), slot in zip(marks.items(), order):
        await noise(slot, 2)
        await s.set(slot, ('value', v) if rng.random() < 0.5 else ('pair', s.content[m - 1], v))
        await noise((slot + 1) % 4, 2)
        i, _ = await s.at_stop()
        assert i == m
        await s.set(slot, rng.choice((None, ('value', v))))
        await s.resume()
    s.slots = [None] * 4
    await s.drained()


async def every(w, rng):
    """A single step on the wire, resumed at once, then switched off."""
    s = Session(w, rng, 460_800)
    await s.begin([None, None, None, ('every',)])
    s.content = random_bytes(rng, 24)
    w.start(s.sender.send(list(s.content)))
    for k in range(20):
        i, where = await s.at_stop(look=k % 4 == 0)
        assert i == k
        if k % 4 == 0:
            await s.edit(where, 0, rng.randrange(256))
        if k == 19:
            await s.set(3, None)
        await s.resume()
    await s.drained()


async def arm_in_traffic(w, rng):
    """A breakpoint armed at any moment for bytes that pass all the time. The
    first stop can not be predicted, but it must be at a match, soon, with
    the right queue. Some are taken away again after the resume."""
    s = Session(w, rng, 460_800, rng.uniform(-0.02, 0.02))
    await s.begin()
    s.content = [rng.choice((0x20, 0x21)) for _ in range(90)]
    w.start(s.sender.send(list(s.content), lambda: rng.choice((0, 0, 0, 2 * rng.random()))))

    async def stop(what):
        s.t_stop = w.now()
        await w.sleep(1.2 * s.bit)
        s.i = i = len(s.got())
        _, _, data = await s.queue()
        assert data and data == s.content[i:i + len(data)], f'stop at {i}: {data} wait'
        hit = (what[0] == 'every' or what[0] == 'value' and s.content[i] == what[1]
               or i and what[1:] == (s.content[i - 1], s.content[i]))
        assert hit, f'a stop before byte {i} that does not match {what}'

    for _ in range(7):
        await w.sleep(s.bit * 40 * rng.random())
        slot = rng.randrange(4)
        what = rng.choice((('every',), ('value', 0x21), ('pair', 0x20, 0x21)))
        n = len(s.got())
        await s.set(slot, what)
        end = w.now() + 60 * s.bit      # some matches are rare: then no stop
        while not w.irq() and w.now() < end:
            await w.sleep(s.bit / 16)
        if what[0] == 'every' and len(s.sender.ends) < 80:
            assert w.irq(), f'no stop at a single step, {n} bytes before it'
        before = rng.random() < 0.5 and w.irq()     # empty the slot before the resume
        if w.irq():
            await stop(what)
            if before:
                await s.set(slot, None)
            await s.resume()
        if not before:
            await s.set(slot, None)
        await w.sleep(24 * s.bit)
        if w.irq():
            assert not before, 'a stop from a slot that is empty'
            await stop(what)
            await s.resume()
    s.slots = [None] * 4
    end = w.now() + 1000 * s.bit
    while len(s.got()) < 90 and w.now() < end:
        await w.sleep(10 * s.bit)
    await s.drained()


async def paused_slot(w, rng):
    """The receiver's RTS is high and a byte waits. A breakpoint set now for
    that byte must stop it, and one removed now must not."""
    s = Session(w, rng, 460_800)
    await s.begin([('value', 0x61)])
    s.content = [0x60]
    await s.sender.send([0x60])
    await w.sleep(15 * s.bit)
    w.pin(1, 1)
    await w.sleep(5 * s.bit)
    s.content += [0x62, 0x63]
    await s.sender.send([0x62, 0x63])
    await w.sleep(20 * s.bit)
    await s.set(1, ('value', 0x62))
    await w.sleep(5 * s.bit)
    w.pin(1, 0)
    await s.at_stop()
    await s.resume()
    await s.drained()


async def paused_slots(w, rng):
    """Not blind: written with the fix for set_while_paused, by the session that
    made it. Slots are set, replaced and emptied in pauses of the receiver. The
    byte that waits stops as soon as a slot matches, and only once."""
    s = Session(w, rng, 460_800)
    few = [0, 0x41, 0x42, 0xFF]

    def what():
        return rng.choice((None, ('value', rng.choice(few)), ('value', rng.choice(few)),
                           ('pair', rng.choice(few), rng.choice(few)), ('every',)))
    await s.begin()
    s.content = [0x33]
    await s.sender.send([0x33])
    await s.drained()
    for _ in range(8):
        w.pin(1, 1)
        await w.sleep(s.bit)
        first, new = len(s.content), [rng.choice(few) for _ in range(rng.randrange(1, 4))]
        s.content += new
        await s.sender.send(new)
        await w.sleep(5 * s.bit)
        for change in range(rng.randrange(1, 5)):
            if change:
                await s.set(rng.randrange(4), what())
                await w.sleep(5 * s.bit)
            if s.next_stop() == first:
                await s.at_stop()
                await w.sleep(5 * s.bit * rng.random())
                await s.resume()
                await w.sleep(5 * s.bit)
            assert not w.irq(), 'a stop that no slot asks for'
        assert len(s.got()) == first, 'a byte left while RTS was high'
        w.pin(1, 0)
        await s.through()
        await s.drained()


# ----------------------------------------------------------------- 8: the limit

async def limit_flow(w, rng, extra):
    """A long stop with a sender that has flow control. Nothing is lost."""
    s = Session(w, rng, 460_800, rng.choice((-0.02, 0.02)), extra=extra)
    await s.begin([('value', 0xF1)])
    s.content = random_bytes(rng, rng.randrange(1, 20))
    s.content = [b for b in s.content if b != 0xF1] + [0xF1] \
        + [rng.randrange(0xF0) for _ in range(75)]
    w.start(s.sender.send(list(s.content)))
    await s.at_stop()
    await w.sleep(700 * s.bit)
    _, where, data = await s.queue()
    w.note(f'extra {extra}: {len(data)} wait')
    assert w.cts.at(w.now()) == 1, 'CTS is low with a full ring'
    assert data == s.content[s.i:s.i + len(data)]
    assert 40 + extra <= len(data) <= 46 + extra, f'{len(data)} wait'
    await s.edit(where, len(data) - 1, 0xEF)
    await s.edit(where, 0, 0xEE)
    await s.resume()
    await s.drained()


async def limit_bare(w, rng, count):
    """No flow control: `count` bytes wait at a stop, the one at the stop
    with them. Up to 63 nothing is lost."""
    s = Session(w, rng, 460_800, 0.02, extra=None)
    await s.begin([('value', 0xF1)])
    lead = [rng.randrange(0xF0) for _ in range(rng.randrange(0, 5))]
    s.content = lead + [0xF1] + [rng.randrange(0xF0) for _ in range(count - 1)]
    await s.sender.send(list(s.content))
    await s.at_stop()
    await w.sleep(5 * s.bit)
    _, _, data = await s.queue()
    assert len(data) == count, f'{len(data)} wait'
    await s.resume()
    await w.sleep(700 * s.bit)
    s.content += [1, 2, 3]
    await s.sender.send([1, 2, 3])
    await s.drained()


async def overflow(w, rng, count):
    """More than 63 bytes in a stop without flow control. The README says that
    bytes are lost. What comes must be good frames, in order, and the traffic
    after it must be right. The log says how much is left."""
    s = Session(w, rng, 460_800, 0.0, extra=None)
    await s.begin([('value', 0xF1)])
    s.content = [0xF1] + [k + 1 for k in range(count - 1)]
    await s.sender.send(list(s.content))
    await s.at_stop(look=False)
    await w.sleep(5 * s.bit)
    _, _, data = await s.queue()
    await s.resume()
    await w.sleep(750 * s.bit)
    left = [g[1] for g in s.got()]
    w.note(f'{count} came into the stop, the queue said {len(data)}, {len(left)} left the chip')
    rest = iter(s.content)
    assert all(b in rest for b in left), f'{left} is not a part of what was sent'
    s.content = left + [1, 2, 3]
    await s.sender.send([1, 2, 3])
    await s.drained()


async def full_ring_race(w, rng):
    """63 bytes wait and one more is on its way when the host resumes. The
    byte at the stop leaves the ring before the new one needs its place."""
    s = Session(w, rng, 460_800, 0.0, extra=None)
    await s.begin([('value', 0xF1)])
    s.content = [0xF1] + [rng.randrange(0xF0) for _ in range(63)]
    await s.sender.send(s.content[:63])
    await s.at_stop()
    wait = 11 * s.bit * rng.random()
    w.start(s.sender.send(s.content[63:]))
    task = w.now() + wait - 2 * 56 * 12 * CLOCK_PS      # the writes of a resume
    await w.sleep(max(0, task - w.now()))
    await s.resume()
    await s.drained()


# ------------------------------------------------------ 9: the receiver's RTS

async def rts_random(w, rng, with_stops):
    """RTS goes up and down at any moment, during stops and resumes too."""
    s = Session(w, rng, 460_800, rng.choice((-0.02, 0.02)), extra=rng.choice((0, 3, 16)))
    await s.begin([('value', 0xF1)] if with_stops else [])
    s.content = [0xF1 if with_stops and rng.random() < 0.15 else rng.randrange(0xF0)
                 for _ in range(60)]
    live = [True]

    async def toggle():
        while live:
            await w.sleep(s.bit * rng.choice((0.3, 1, 5, 9.9, 10.2, 25, 30 * rng.random())))
            w.pin(1, 1)
            await w.sleep(s.bit * rng.choice((0.1, 0.5, 2, 10, 40 * rng.random())))
            w.pin(1, 0)
    w.start(toggle())
    w.start(s.sender.send(list(s.content)))
    while s.next_stop() is not None:
        await s.at_stop(bytes_=250)
        await s.resume()
    end = w.now() + 1500 * s.bit
    while len(s.got()) < len(s.content) and w.now() < end:
        await w.sleep(10 * s.bit)
    live.clear()
    await w.sleep(60 * s.bit)
    await s.drained()


async def rts_long(w, rng):
    """The receiver says stop for long: the ring fills, CTS goes high, nothing
    is lost, and a stop, an edit and a resume work in the pause."""
    s = Session(w, rng, 460_800, 0.02, extra=16)
    await s.begin([('value', 0xF1)])
    s.content = [rng.randrange(0xF0) for _ in range(80)]
    s.content[4] = 0xF1
    w.start(s.sender.send(list(s.content)))
    await w.sleep(s.bit * (15 + 10 * rng.random()))
    w.pin(1, 1)
    await w.sleep(780 * s.bit)
    assert w.cts.at(w.now()) == 1, 'CTS stays low'
    count = len(s.got())
    assert count <= 4
    w.pin(1, 0)
    _, where = await s.at_stop()
    w.pin(1, 1)
    await s.edit(where, 0, 0xF7)
    await s.edit(where, 1, 0xF8)
    await s.resume()
    await w.sleep(60 * s.bit)
    assert len(s.got()) == 4, 'a byte left while RTS was high'
    w.pin(1, 0)
    await s.drained()


# ------------------------------------------------------------------- 10: more

async def slow_baud(w, rng, baud, count):
    """A low rate and a fast host: stops resumed at once, slots changed."""
    s = Session(w, rng, baud, rng.choice((-0.02, 0.02)))
    await s.begin([('every',)])
    s.content = random_bytes(rng, count)
    w.start(s.sender.send(list(s.content)))
    for k in range(count):
        await s.at_stop(look=False)
        await s.resume()
    await s.drained()


async def slot_noise(w, rng, baud, count):
    """All slots change all the time between breakpoints that no byte of the
    traffic matches. No stop may come from a half-written slot, and one
    breakpoint that is set all the time must work."""
    s = Session(w, rng, baud, 0.0)
    keep = rng.randrange(4)
    slots = [None] * 4
    slots[keep] = ('value', 0x77)
    await s.begin(slots)
    s.content = [rng.choice((0, 0, 1, 0x20, 10, 255)) for _ in range(count - 2)] + [0x77, 0]
    w.start(s.sender.send(list(s.content)))
    while not w.irq():
        slot = rng.choice([k for k in range(4) if k != keep])
        v = rng.choice((0x90, 0x91))
        await s.set(slot, rng.choice((None, ('value', v), ('pair', v, 0), ('pair', 0, v))))
    await s.at_stop()
    await s.resume()
    await s.drained()


async def fuzz(w, rng, count=70, baud=460_800):
    """Any mixture: slots, edits, gaps, RTS and the host's delays. Every byte
    and every stop is predicted."""
    few = [rng.randrange(256) for _ in range(rng.choice((3, 5, 12)))] + [0, 255]
    pick = lambda: rng.choice(few)

    def what():
        return rng.choice((None, ('value', pick()), ('pair', pick(), pick()),
                           ('pair', pick(), pick()), ('every',) if rng.random() < 0.1 else None))
    s = Session(w, rng, baud, rng.uniform(-0.02, 0.02), extra=rng.choice((0, 1, 16)))
    await s.begin([what() for _ in range(4)])
    s.content = [pick() if rng.random() < 0.8 else rng.randrange(256) for _ in range(count)]
    if any(x and x[0] == 'pair' and x[1:] in ((0, s.content[0]), (10, s.content[0])) for x in s.slots):
        s.content[0] ^= 0x55        # first_pair has this case
    rest = rng.choice((0, 1, 30))
    w.start(s.sender.send(list(s.content), lambda: rng.choice((0, 0, rng.random(), rest))))
    rts = rng.random() < 0.5

    async def toggle():
        while rts:
            await w.sleep(s.bit * 60 * rng.random())
            w.pin(1, 1)
            await w.sleep(s.bit * 30 * rng.random())
            w.pin(1, 0)
    w.start(toggle())
    while s.next_stop() is not None:
        look = rng.random() < 0.6
        i, where = await s.at_stop(look, 300)
        if look:
            for k in range(len(where)):
                if rng.random() < 0.15:
                    await s.edit(where, k, pick())
        if rng.random() < 0.3:
            await s.set(rng.randrange(4), what())
        if rng.random() < 0.2:
            await w.sleep(s.bit * rng.choice((5, 100, 700)))
        await s.resume()
    rts = False
    await w.sleep(100 * s.bit)
    end = w.now() + 13 * count * s.bit
    while len(s.got()) < count and w.now() < end:
        await w.sleep(10 * s.bit)
    await s.drained()


# ------------------------------------------------------------------ the tests

# name: (scenario, arguments). The model script reads this table too.
SCENARIOS = {
    'clocks_fast': (clocks, (460_800, 0.02, 40)),
    'clocks_slow': (clocks, (460_800, -0.02, 40)),
    'clocks_115200_fast': (clocks, (115_200, 0.02, 8)),
    'clocks_115200_slow': (clocks, (115_200, -0.02, 8)),
    'clocks_468750_fast': (clocks, (468_750, 0.02, 30)),
    'clocks_468750_slow': (clocks, (468_750, -0.02, 30)),
    'clocks_230400': (clocks, (230_400, 0.02, 12)),
    'clocks_19200': (clocks, (19_200, -0.02, 2)),
    'gaps': (gaps, ()),
    'spacing_full_slots': (spacing, (True,)),
    'spacing_empty_slots': (spacing, (False,)),
    'breaks': (breaks, ()),
    'breaks_in_stop': (breaks, (True,)),
    'no_stop_bit': (no_stop_bit, (12,)),
    'no_stop_bit_short_idle': (no_stop_bit, (1,)),
    'glitches': (glitches, ()),
    'dirty_line_in_stop': (bad_and_good, ()),
    'ring_edges': (ring_edges, ()),
    'pairs': (pairs, ()),
    'first_pair': (first_pair, (0x33,)),
    'first_pair_zero': (first_pair, (0,)),
    'first_pair_newline': (first_pair, (10,)),
    'edit_to_match': (edit_to_match, ()),
    'set_in_traffic': (set_in_traffic, ()),
    'arm_in_traffic': (arm_in_traffic, ()),
    'every_byte': (every, ()),
    'set_while_paused': (paused_slot, ()),
    'slots_in_pauses': (paused_slots, ()),
    'limit_flow_0': (limit_flow, (0,)),
    'limit_flow_16': (limit_flow, (16,)),
    'limit_bare_62': (limit_bare, (62,)),
    'limit_bare_63': (limit_bare, (63,)),
    'full_ring_race': (full_ring_race, ()),
    'overflow_64': (overflow, (64,)),
    'overflow_70': (overflow, (70,)),
    'rts_random': (rts_random, (False,)),
    'rts_random_stops': (rts_random, (True,)),
    'rts_long': (rts_long, ()),
    'slow_baud': (slow_baud, (9600, 2)),
    'slot_noise': (slot_noise, (460_800, 60)),
    'slot_noise_9600': (slot_noise, (9600, 3)),
    'fuzz': (fuzz, ()),
}


async def play(dut, name):
    scenario, args = SCENARIOS[name]
    w = CocotbWorld(dut)
    w.note = dut._log.info
    await scenario(w, random.Random(f'{name} {SEED}'), *args)


# --- one test per scenario


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_clocks_fast(dut):
    await play(dut, 'clocks_fast')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_clocks_slow(dut):
    await play(dut, 'clocks_slow')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_clocks_115200_fast(dut):
    await play(dut, 'clocks_115200_fast')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_clocks_115200_slow(dut):
    await play(dut, 'clocks_115200_slow')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_clocks_468750_fast(dut):
    await play(dut, 'clocks_468750_fast')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_clocks_468750_slow(dut):
    await play(dut, 'clocks_468750_slow')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_clocks_230400(dut):
    await play(dut, 'clocks_230400')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_clocks_19200(dut):
    await play(dut, 'clocks_19200')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_gaps(dut):
    await play(dut, 'gaps')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_spacing_full_slots(dut):
    await play(dut, 'spacing_full_slots')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_spacing_empty_slots(dut):
    await play(dut, 'spacing_empty_slots')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_breaks(dut):
    await play(dut, 'breaks')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_breaks_in_stop(dut):
    await play(dut, 'breaks_in_stop')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_no_stop_bit(dut):
    await play(dut, 'no_stop_bit')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_no_stop_bit_short_idle(dut):
    await play(dut, 'no_stop_bit_short_idle')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_glitches(dut):
    await play(dut, 'glitches')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_dirty_line_in_stop(dut):
    await play(dut, 'dirty_line_in_stop')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_ring_edges(dut):
    await play(dut, 'ring_edges')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_pairs(dut):
    await play(dut, 'pairs')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_first_pair(dut):
    await play(dut, 'first_pair')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_first_pair_zero(dut):
    await play(dut, 'first_pair_zero')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_first_pair_newline(dut):
    await play(dut, 'first_pair_newline')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_edit_to_match(dut):
    await play(dut, 'edit_to_match')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_set_in_traffic(dut):
    await play(dut, 'set_in_traffic')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_arm_in_traffic(dut):
    await play(dut, 'arm_in_traffic')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_every_byte(dut):
    await play(dut, 'every_byte')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_set_while_paused(dut):
    await play(dut, 'set_while_paused')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_uart_break_slots_in_pauses(dut):
    await play(dut, 'slots_in_pauses')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_limit_flow_0(dut):
    await play(dut, 'limit_flow_0')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_limit_flow_16(dut):
    await play(dut, 'limit_flow_16')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_limit_bare_62(dut):
    await play(dut, 'limit_bare_62')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_limit_bare_63(dut):
    await play(dut, 'limit_bare_63')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_full_ring_race(dut):
    await play(dut, 'full_ring_race')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_overflow_64(dut):
    await play(dut, 'overflow_64')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_overflow_70(dut):
    await play(dut, 'overflow_70')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_rts_random(dut):
    await play(dut, 'rts_random')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_rts_random_stops(dut):
    await play(dut, 'rts_random_stops')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_rts_long(dut):
    await play(dut, 'rts_long')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_slow_baud(dut):
    await play(dut, 'slow_baud')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_slot_noise(dut):
    await play(dut, 'slot_noise')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_slot_noise_9600(dut):
    await play(dut, 'slot_noise_9600')


@cocotb.test(timeout_time=30, timeout_unit='ms')
async def chip_blind_uart_break_fuzz(dut):
    await play(dut, 'fuzz')
