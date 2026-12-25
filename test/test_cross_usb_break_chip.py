# SPDX-License-Identifier: Apache-2.0
"""Second test of programs/usb_break, breakpoints in a USB low-speed cable, by
a session that has not read the program, its first test or the demo's bench.
Sources: general knowledge of USB 2.0 chapters 7 to 9, the program's README and
the calls of tools/chameleon/usbbreak.py. Packets are built and checked by
indep_usb.py, written by the second reader of programs/usb_ls.

A computer is on uio[1:0], a device on uio[3:2], D- first, and the chip is
between them. Both are models written here. They keep the rules of the
standard, but use all the room it gives: clocks 1.5 % off, the shortest and
the longest gaps, lost and damaged packets, a SETUP at any time. Each side
checks every packet that the chip sends: sync, stuffing, CRC, the end of the
packet, edges within 25 ns, the time to an answer, and that no wire has two
drivers. A test then compares what one side sent with what the other got."""

import os
import random
from collections import defaultdict, deque, namedtuple

import cocotb
from cocotb.triggers import Event, First, Lock, ReadWrite, Timer, ValueChange

from test import reset
from chameleon import asm, usbbreak
from blind_bench import ROOT, rng
from indep_usb import (ACK, BIT, DATA0, DATA1, IN, NAK, NAMES, OUT, SETUP, STALL, data, parse,
                       pid_bits, states, token)

SET_ADDRESS, SET_CONFIGURATION = 5, 9
TRACE = os.environ.get('USB_TRACE') == '1'      # print every packet
WORDS = {OUT: 'OUT', IN: 'IN', SETUP: 'SETUP', DATA0: 'DATA0', DATA1: 'DATA1', ACK: 'ACK',
         NAK: 'NAK', STALL: 'STALL'}
FLIP = DATA0 ^ DATA1
IRQ_PIN = 6
MS = 1_000_000_000                      # ps
PINS = {'J': 1, 'K': 2, '0': 0, '1': 3}  # bit 0 is D-, bit 1 is D+
STATE = {v: k for k, v in PINS.items()}

Packet = namedtuple('Packet', 'pid body start end')


def now():
    return cocotb.utils.get_sim_time('ps')


async def until(t):
    if t > now():
        await Timer(round(t - now()), 'ps')


async def bits(n):
    await Timer(max(1, round(n * BIT)), 'ps')


def request(kind, number, value=0, index=0, length=0):
    return bytes([kind, number]) + b''.join(v.to_bytes(2, 'little') for v in (value, index, length))


def damaged(line_bits, rand):
    """The bits of a packet with an error that its receiver must notice."""
    while True:
        bad = list(line_bits)
        if rand.random() < 0.7:
            bad[rand.randrange(len(bad))] ^= 1
        else:
            del bad[rand.randrange(1, len(bad)):]
        try:
            parse(states(bad))
        except (AssertionError, KeyError):
            return bad


def without_stuffing(line_bits):
    """The line states of a packet whose sender forgets the bit after six ones."""
    level, out = 1, []
    for b in [0] * 7 + [1] + list(line_bits):
        level ^= b == 0
        out.append('J' if level else 'K')
    assert out + ['0', '0', 'J'] != states(line_bits), 'nothing to forget'
    return out + ['0', '0', 'J']


def without_pid(line_bits):
    """The line states of a packet with one wrong bit in its PID."""
    return states([line_bits[0] ^ 1] + list(line_bits[1:]))


def trace(cable, who, pid, body, note=''):
    if TRACE:
        body = body.hex() if isinstance(body, bytes) else body or ''
        print('%10.1f us %-15s %s %s %s %s' % (now() / 1e6, cable, who, WORDS.get(pid, pid), body,
                                              note))


class Faults:
    """What goes wrong next. `plan` has lists of actions by name, one for each
    occasion: 'lose', 'damage', or a function that gives the line states. With `rate`, faults come at random, two in a row at most."""

    def __init__(self, rand):
        self.rand, self.plan, self.rate = rand, defaultdict(deque), 0
        self.count = self.row = 0

    def hit(self, name):
        what = None
        if self.plan[name]:
            what = self.plan[name].popleft()
        elif self.rate and self.row < 2 and self.rand.random() < self.rate:
            what = self.rand.choice(('lose', 'damage'))
        self.row = self.row + 1 if what else 0
        self.count += bool(what)
        return what

    def some(self, name, actions, count):
        """Plan for `count` occasions, two faults in a row at most: a computer
        gives up after three."""
        plan = []
        for _ in range(count):
            what = self.rand.choice(actions)
            plan.append(None if plan[-2:] and all(plan[-2:]) and len(plan) > 1 else what)
        self.plan[name] += plan
        return plan


class Pads:
    def __init__(self, dut):
        self.dut, self.cables = dut, []
        for sig in (dut.uio_out, dut.uio_oe):
            cocotb.start_soon(self._watch(sig))

    async def _watch(self, sig):
        while True:
            await ValueChange(sig)
            await ReadWrite()
            for c in self.cables:
                c.update()

    def write(self):
        self.dut.uio_in.value = sum(PINS[c.state] << c.base for c in self.cables)


class Cable:
    """D- on uio[base], D+ on the next one. The pull-up on D- makes it J when
    nobody drives. `packets` has what the chip sent."""

    def __init__(self, pads, base, name):
        self.pads, self.base, self.name = pads, base, name
        self.mine = self.chip = None
        self.state = 'J'
        self.since = now()              # of the state
        self.longest = 0                # J without a break
        self.quiet = 0                  # when the last SE0 ended
        self.packets, self.taken = [], 0
        self.resets, self.alive = [], []
        self.edges = []                 # of the packet the chip is sending
        self.last = 'J'
        self.event = Event()
        self.cut = False
        self.killing = False            # a reset may cross what the chip sends
        self.fight = None
        self.problems = []
        pads.cables.append(self)

    def update(self):
        dut, t = self.pads.dut, now()
        oe = int(dut.uio_oe.value) >> self.base & 3
        chip = STATE[int(dut.uio_out.value) >> self.base & 3] if oe == 3 else None
        if oe in (1, 2):
            self.problems.append('%s: one line of the pair is driven alone' % self.name)
        if self.fight is not None and t - self.fight > 2_000:
            self.problems.append('%s: two drivers at %d ns' % (self.name, self.fight // 1000))
        self.fight = t if chip and self.mine and not self.killing else None
        self.chip = chip
        state = self.mine or chip or 'J'
        if state != self.state:
            if self.state == 'J':
                self.longest = max(self.longest, t - self.since)
            if self.state == '0' and state == 'J':
                self.quiet = t
            self.state, self.since = state, t
        self.pads.write()
        self._listen(chip or 'J', chip is None, t)

    def _listen(self, s, released, t):
        if s == self.last:
            return
        self.last = s
        if s == '1':
            self.problems.append('%s: the chip drives SE1' % self.name)
        if not self.edges and s == 'J':
            return
        self.edges.append((t, s))
        count = len(self.packets)
        if s == 'J' and self.edges[0][1] == '0':
            length = t - self.edges[0][0]
            (self.alive if length < 3 * BIT else self.resets).append(
                (self.edges[0][0], length))
            self.packets.append(Packet('alive' if length < 3 * BIT else 'reset', None,
                                       self.edges[0][0], t))
            self.edges = []
        elif s == 'J' and self.edges[-2][1] == '0':
            self.packets.append(self._decode())
            self.edges = []
        elif s == 'J' and released:
            if not self.killing:
                self.problems.append('%s: the chip let go in a packet' % self.name)
            self.edges = []
        for p in self.packets[count:]:
            trace(self.name, 'chip', p.pid, p.body)
        self.event.set()
        self.event.clear()

    def _decode(self):
        start, line = self.edges[0][0], []
        try:
            for (t, s), (u, _) in zip(self.edges, self.edges[1:]):
                off = (u - start) / BIT
                assert abs(off - round(off)) * BIT < 25_000, 'an edge at %.3f bits' % off
                line += [s] * round((u - t) / BIT)
            pid, body = parse(line + ['J'])
        except (AssertionError, KeyError) as e:
            pid, body = None, None
            if not self.killing:
                self.problems.append('%s: bad packet from the chip at %d ns: %s %s' % (
                    self.name, start // 1000, e, ''.join(line)))
        return Packet(pid, body, start, self.edges[-1][0])

    # The partner's side.

    def drive(self, state):
        self.mine = state
        self.update()

    async def play(self, line, bit, eop=2.0, skew=0):
        """Drive line states, then let go. `skew` is the time between the two
        lines of one edge, with SE0 or SE1 in between."""
        t, last = now(), 'J'
        for s in line:
            if skew and s != last and s != '0' and last != '0':
                self.drive('0' if s == 'K' else '1')
                await Timer(skew, 'ps')
            self.drive(s)
            t += bit * (eop / 2 if s == '0' else 1)
            await until(t)
            if self.cut:                # a reset took the line
                return
            last = s
        self.drive(None)

    async def next(self, limit=None):
        """The next packet of the chip, or None if none has begun `limit` bit
        times after the end of the last packet on the cable."""
        while len(self.packets) == self.taken:
            if limit is None or self.edges:
                await self.event.wait()
                continue
            left = self.quiet + limit * BIT - now()
            if left <= 0:
                return None
            await First(self.event.wait(), Timer(round(left) + 1, 'ps'))
        self.taken += 1
        return self.packets[self.taken - 1]


class Partner:
    """What the computer and the device have in common: a clock and gaps."""

    def __init__(self, cable, rand):
        self.cable, self.rand = cable, rand
        self.rate = 1.0                 # above 1: a fast clock
        self.gap = (2.1, 7)             # bit times before a packet
        self.eop = (2.0, 2.0)           # bit times of SE0: 1.25 to 1.5 us are legal
        self.skew = 0
        self.faults = Faults(rand)

    async def send(self, packet, gap=None, line=None):
        gap = self.rand.uniform(*self.gap) if gap is None else gap
        await until(self.cable.quiet + gap * BIT)
        await self.cable.play(line or states(packet), BIT / self.rate, self.rand.uniform(*self.eop),
                              self.skew)

    async def lose(self, packet):
        """The time of a packet, without the packet."""
        await until(self.cable.quiet + 3 * BIT)
        await bits(len(states(packet)))
        self.cable.quiet = now()

    async def say(self, name, packet, gap=None):
        """Send, unless a fault is due. True if it went out whole."""
        what = self.faults.hit(name)
        if TRACE:
            pid, body = parse(states(packet))
            trace(self.cable.name, 'partner', pid, body, what or '')
        if what == 'lose':
            await self.lose(packet)
        elif what == 'damage':
            bad = damaged(packet, self.rand)
            trace(self.cable.name, 'instead', '', ''.join(map(str, bad)))
            await self.send(bad, gap)
        else:
            await self.send(packet, gap, what and what(packet))
        return not what


# The device. It answers any vendor request, and the answer follows from the
# request, so the computer's side can predict it: wValue is the length that the
# device has, wLength what the computer asks for.

NO_ANSWER, REFUSE = 0x66, 0x77


def payload(req):
    r = random.Random(bytes(req).hex())
    size = int.from_bytes(req[2:4], 'little')
    return bytes(r.choice((0, 0xFF, 0xFE, r.randrange(256))) for _ in range(size))


class Device(Partner):
    def __init__(self, cable, rand):
        super().__init__(cable, rand)
        self.naks = (0, 0)              # how often a request gets NAK first
        self.dead = False
        self.endpoints = {1}
        self.log = []                   # SETUPs, and what each transfer brought
        self.taken = defaultdict(list)  # reports that the chip has acknowledged
        self.outs = defaultdict(list)
        self.asked = defaultdict(int)
        self.reports = defaultdict(deque)
        self.problems = []
        self.silent_at = None
        self.clear()
        cocotb.start_soon(self.run())

    def clear(self):
        """A bus reset."""
        self.addr, self.ctl, self.wait = 0, None, 0
        self.toggle = defaultdict(lambda: DATA0)
        self.out_toggle = defaultdict(lambda: DATA0)
        self.out_now = {}

    def bad(self, text):
        self.problems.append('device: %s at %d ns' % (text, now() // 1000))

    def silent(self):
        self.silent_at = self.cable.quiet

    async def hear(self, limit=None):
        """The next packet that arrives whole. A keep-alive is no packet."""
        while True:
            p = await self.cable.next(limit)
            if p is None:
                return None
            if self.silent_at is not None:
                if p.pid != 'reset' and p.start - self.silent_at < 15.9 * BIT:
                    self.bad('the chip waited %.1f bit times for an answer' % (
                        (p.start - self.silent_at) / BIT))
                self.silent_at = None
            if p.pid == 'alive':
                if limit:
                    self.bad('a keep-alive inside a transaction')
                continue
            if p.pid == 'reset':
                self.clear()
                return p if limit else await self.hear()
            if self.dead or self.faults.hit('hear ' + NAMES.get(p.pid, 'junk')):
                if p.pid in (IN, DATA0, DATA1):     # the chip waits for an answer now
                    self.silent()
                if limit:
                    return None
                continue
            return p

    async def run(self):
        while True:
            p = await self.hear()
            while p and p.pid in (SETUP, OUT, IN):
                p = await self.transaction(p)
            if p and p.pid != 'reset':
                # Right after a fault, data or an ACK can come alone.
                if not self.faults.count:
                    self.bad('%s without a token' % NAMES.get(p.pid, p.pid))
                if NAMES.get(p.pid) == 'data':
                    self.silent()

    async def transaction(self, p):
        """One transaction. Returns a packet that does not belong to it."""
        addr, ep = p.body
        if addr != self.addr:
            self.bad('a token for address %d, not %d' % (addr, self.addr))
            self.silent()
            return None
        if p.pid == IN:
            return await self.give(ep)
        q = await self.hear(20)
        if q is None:
            return None
        if NAMES.get(q.pid) != 'data':
            return q
        gap = (q.start - p.end) / BIT
        if not 1.95 <= gap <= 16:
            self.bad('%.1f bit times between token and data' % gap)
        if p.pid == SETUP:
            if ep or q.pid != DATA0 or len(q.body) != 8:
                self.bad('SETUP with %s' % (q,))
                return None
            self.start(q.body)
            await self.say('say handshake', pid_bits(ACK))
            return None
        answer = self.take(ep, q)
        if answer is None:
            self.silent()
        else:
            await self.say('say handshake', pid_bits(answer))
        return None

    def start(self, req):
        self.log.append(('setup', req))
        size, reads = int.from_bytes(req[6:8], 'little'), bool(req[0] & 0x80)
        self.wait = self.rand.randint(*self.naks)
        body = b''
        if reads:
            body = payload(req)[:size]
        self.ctl = dict(req=req, reads=reads, size=size, left=body, body=body, got=b'',
                        pid=DATA1, now=None, stall=req[1] == REFUSE, mute=req[1] == NO_ANSWER,
                        status=not size, short=len(body) < size, done=False)

    def finish(self, c):
        if not c['done']:
            c['done'] = True
            self.log.append(('done', c['req'], c['got']))

    def busy(self):
        if self.wait:
            self.wait -= 1
            return True
        self.wait = self.rand.randint(*self.naks)
        return False

    def take(self, ep, q):
        """OUT data. Returns the handshake, or None for silence."""
        if ep:
            if ep not in self.endpoints:
                return None
            if self.busy():
                return NAK
            if q.pid == self.out_toggle[ep]:
                self.outs[ep].append(q.body)
                self.out_toggle[ep] ^= FLIP
            return ACK
        c = self.ctl
        if c is None:
            self.bad('OUT without a request')
            return None
        if c['mute']:
            return None
        if c['stall']:
            return STALL
        if self.busy():
            return NAK
        if c['reads']:                  # the status stage, early or not
            if q.pid != DATA1 or q.body:
                self.bad('status stage with %s' % (q,))
            self.finish(c)
            return ACK
        if q.pid == c['pid']:
            if c['status']:
                self.bad('more data than wLength')
            c['got'] += q.body
            c['pid'] ^= FLIP
            c['status'] = len(c['got']) >= c['size']
        return ACK

    async def give(self, ep):
        """IN."""
        self.asked[ep] += 1
        commit = lambda: None
        if ep:
            if ep not in self.endpoints:
                self.silent()
                return None
            if ep not in self.out_now:
                if not self.reports[ep]:
                    await self.say('say handshake', pid_bits(NAK))
                    return None
                self.out_now[ep] = self.reports[ep].popleft()
            body, pid = self.out_now[ep], self.toggle[ep]
            if body == 'stall':
                del self.out_now[ep]
                await self.say('say handshake', pid_bits(STALL))
                return None

            def commit():
                del self.out_now[ep]
                self.toggle[ep] ^= FLIP
                self.taken[ep].append(body)
        else:
            c = self.ctl
            if c is None or c['mute']:
                if c is None:
                    self.bad('IN without a request')
                self.silent()
                return None
            if c['stall'] or self.busy():
                await self.say('say handshake', pid_bits(STALL if c['stall'] else NAK))
                return None
            if c['reads']:
                if c['now'] is None:
                    if not c['left'] and not c['short'] or c['done']:
                        if not self.faults.count:
                            self.bad('IN after the last data')
                        await self.say('say handshake', pid_bits(NAK))
                        return None
                    c['now'], c['left'] = c['left'][:8], c['left'][8:]
                    if len(c['now']) < 8:
                        c['short'] = False
                body, pid = c['now'], c['pid']

                def commit():
                    c['now'] = None
                    c['pid'] ^= FLIP
            else:
                if not c['status']:
                    if not self.faults.count:
                        self.bad('status stage after %d of %d bytes' % (len(c['got']), c['size']))
                    await self.say('say handshake', pid_bits(NAK))
                    return None
                body, pid = b'', DATA1
                self.finish(c)

                def commit():
                    if c['req'][:2] == bytes([0, SET_ADDRESS]):
                        self.addr = c['req'][2] & 0x7F
        whole = await self.say('say data', data(pid, body))
        sent = self.cable.quiet
        q = await self.hear(20)
        if q is None:
            self.silent_at = None       # no answer is due from this side
            return None
        if q.pid != ACK:
            return q
        if not whole:
            self.bad('ACK for a damaged packet')
        gap = (q.start - sent) / BIT
        if not 1.95 <= gap <= 7.5:
            self.bad('ACK after %.1f bit times' % gap)
        commit()
        return None


class Computer(Partner):
    def __init__(self, cable, rand):
        super().__init__(cable, rand)
        self.addr = 0
        self.nak_wait = (2, 40)
        self.answers = []
        self.silences = 0               # that no fault on this cable explains
        self.toggle = defaultdict(lambda: DATA0)
        self.out_toggle = defaultdict(lambda: DATA0)
        self.reports = defaultdict(list)
        self.stalls = defaultdict(int)
        self.polls = defaultdict(int)
        self.lock = Lock()
        self.pause, self.strikes = False, 3
        cocotb.start_soon(self.frames())

    async def frames(self):
        """A low-speed port gets a bare end of packet in each frame."""
        while True:
            await Timer(MS, 'ps')
            async with self.lock:
                if not self.pause and not self.cable.cut:
                    await until(self.cable.quiet + 3 * BIT)
                    await self.cable.play(['0', '0', 'J'], BIT / self.rate)

    async def answer(self):
        eop = self.cable.quiet
        p = await self.cable.next(18)
        if p is None:
            return None
        assert p.pid in (ACK, NAK, STALL, DATA0, DATA1), 'the chip sends %s' % (p,)
        self.answers.append((p.start - eop) / BIT)
        return p

    async def say(self, name, packet, gap=None):
        assert self.cable.taken == len(self.cable.packets), 'the chip spoke unasked: %s' % (
            self.cable.packets[-1],)
        return await super().say(name, packet, gap)

    async def poll(self, addr, ep, gap=None):
        """One IN transaction: a packet, None for silence, or False if a fault
        on this cable took it."""
        async with self.lock:
            self.polls[ep] += 1
            if not await self.say('token', token(IN, addr, ep), gap):
                assert await self.answer() is None, 'an answer to a damaged token'
                return False
            p = await self.answer()
            if p is None:
                self.silences += 1
                return None
            assert p.pid != ACK, 'ACK for IN'
            if p.pid in (DATA0, DATA1):
                if self.faults.hit('answer'):       # it arrives broken: no ACK
                    await until(self.cable.quiet + 18 * BIT)
                    return False
                await self.say('ack', pid_bits(ACK))
            elif self.faults.hit('answer'):
                return False
            return p

    async def give(self, pid, addr, ep, packet_pid, body, gap=None):
        """One SETUP or OUT transaction."""
        async with self.lock:
            whole = await self.say('token', token(pid, addr, ep), gap)
            whole &= await self.say('data', data(packet_pid, body))
            p = await self.answer()
            if not whole:
                assert p is None, 'an answer to a damaged request: %s' % (p,)
                return False
            if p is None:
                self.silences += 1
                return None
            assert p.pid not in (DATA0, DATA1), 'data for OUT'
            assert pid != SETUP or p.pid == ACK, 'a SETUP must get ACK, not %s' % p.pid
            if self.faults.hit('answer'):
                return False
            return p

    async def repeat(self, call, *args, tries=80):
        """Again after NAK. Three silences end it, as in a real host controller,
        which does not count a NAK."""
        silent = 0
        for _ in range(tries):
            p = await call(*args)
            if p is None:
                silent += 1
                if silent == self.strikes:
                    return None
            elif p and p.pid != NAK:
                return p
            await bits(self.rand.uniform(*self.nak_wait))
        raise AssertionError('%d times NAK for %s' % (tries, args[:2]))

    async def setup(self, req, gap=None):
        p = await self.repeat(self.give, SETUP, self.addr, 0, DATA0, req, gap)
        assert p, 'no answer to SETUP'

    async def control(self, req, body=b'', early=None):
        """A control transfer: the data, 'stall' or 'silence'. `early` data
        packets are enough for the computer: it goes to the status stage."""
        size = int.from_bytes(req[6:8], 'little')
        await self.setup(req)
        pid, got, n = DATA1, b'', 0
        ends = {STALL: 'stall'}
        if req[0] & 0x80:
            while len(got) < size and n != early:
                p = await self.repeat(self.poll, self.addr, 0)
                if p is None or p.pid == STALL:
                    return 'stall' if p else 'silence'
                if p.pid != pid:        # seen already, its ACK got lost
                    continue
                got, pid, n = got + p.body, pid ^ FLIP, n + 1
                if len(p.body) < 8:
                    break
            p = await self.repeat(self.give, OUT, self.addr, 0, DATA1, b'')
            return got if p and p.pid == ACK else ends.get(p and p.pid, 'silence')
        for k in range(0, size, 8):
            p = await self.repeat(self.give, OUT, self.addr, 0, pid, body[k:k + 8])
            if p is None or p.pid == STALL:
                return 'stall' if p else 'silence'
            pid ^= FLIP
        p = await self.repeat(self.poll, self.addr, 0)
        if p is None or p.pid == STALL:
            return 'stall' if p else 'silence'
        assert (p.pid, p.body) == (DATA1, b''), 'status stage: %s' % (p,)
        return b''

    async def set_address(self, addr):
        assert await self.control(request(0, SET_ADDRESS, addr)) == b''
        self.addr = addr
        await bits(60)                  # 9.2.6.3 gives the device 2 ms

    async def report(self, ep=1, gap=None):
        """One poll of an interrupt endpoint."""
        p = await self.poll(self.addr, ep, gap)
        if p and p.pid == STALL:
            self.stalls[ep] += 1
        elif p and p.pid != NAK and p.pid == self.toggle[ep]:
            self.reports[ep].append(p.body)
            self.toggle[ep] ^= FLIP
        return p

    async def keep_polling(self, eps=(1,), wait=(20, 120)):
        while True:
            for ep in eps:
                if not self.pause:
                    await self.report(ep)
                await bits(self.rand.uniform(*wait))

    async def collect(self, count, ep=1, polls=60, wait=(20, 80)):
        """Poll until the computer has `count` reports."""
        for _ in range(polls):
            if len(self.reports[ep]) >= count:
                return
            await self.report(ep)
            await bits(self.rand.uniform(*wait))
        raise AssertionError('%d of %d reports: %s' % (
            len(self.reports[ep]), count, self.reports[ep]))

    async def bus_reset(self, us=200):
        """SE0 now, whatever happens on the cable. The real one is 10 ms."""
        self.cable.killing = self.cable.cut = True
        trace(self.cable.name, 'partner', 'reset', None, us)
        self.cable.drive('0')
        await Timer(us, 'us')
        assert self.cable.chip is None, 'the chip drives the line at the end of a reset'
        self.cable.drive(None)
        await bits(2)
        self.cable.killing = self.cable.cut = False
        self.cable.taken = len(self.cable.packets)
        self.addr = 0
        self.toggle.clear()
        self.out_toggle.clear()
        self.lock = Lock()
        await Timer(60, 'us')           # the real one has 10 ms to recover


class Bench:
    def __init__(self, dut, spi, rand):
        self.dut, self.spi, self.rand = dut, spi, rand
        self.pads = Pads(dut)
        self.up = Cable(self.pads, 0, 'computer cable')
        self.down = Cable(self.pads, 2, 'device cable')
        for c in self.pads.cables:
            c.update()
        self.pc, self.dev = Computer(self.up, rand), Device(self.down, rand)
        self.lock, self.stops = Lock(), []

    async def write(self, writes):
        async with self.lock:
            for addr, words in writes:
                await self.spi.write(addr, words)

    # Breakpoints.

    async def arm(self, n, index, value, mask=0xFF):
        await self.write(usbbreak.writes(*usbbreak.breakpoint(
            self.program, n, index, value, mask)))

    async def arm_all(self, n):
        await self.write(usbbreak.writes(*usbbreak.every_report(self.program, n)))

    async def disarm(self, n):
        await self.write(usbbreak.writes(*usbbreak.empty(self.program, n)))

    def stopped(self):
        return int(self.dut.uo_out.value) >> IRQ_PIN & 1

    async def wait_stop(self, us=1500):
        end = now() + us * 1_000_000
        while not self.stopped():
            assert now() < end, 'no stop'
            await Timer(2, 'us')

    async def held(self):
        async with self.lock:
            words = await self.spi.read(usbbreak.BYTES - 1, 9)
        assert words[0] <= 8, words
        return bytes(w & 0xFF for w in words[1:1 + words[0]])

    async def release(self, edits=()):
        await self.write([(usbbreak.BYTES + k, [v]) for k, v in edits])
        await self.write(usbbreak.release())

    async def debugger(self, edit=lambda r: (), hold=(0, 60)):
        """Takes every stop: read, wait, change, go."""
        while True:
            await Timer(2, 'us')
            if self.stopped():
                report = await self.held()
                await Timer(round(self.rand.uniform(*hold)) + 1, 'us')
                assert await self.held() == report, 'the held report changed'
                self.stops.append(report)
                await self.release(edit(report))
                assert not self.stopped(), 'the interrupt stays after release()'

    # Checks.

    def check(self, faults=0):
        """Nothing was wrong on either cable. The computer may have seen as
        many silences as the device's cable had faults, as on a plain cable."""
        problems = self.up.problems + self.down.problems + self.dev.problems
        assert not problems, problems[:8]
        assert all(1.95 <= t <= 7.5 for t in self.pc.answers), (
            min(self.pc.answers), max(self.pc.answers))
        assert self.pc.silences <= faults, '%d silences for %d faults' % (self.pc.silences, faults)
        assert not self.up.resets and not self.up.alive, 'the chip drives SE0 at the computer'
        idle = max(self.down.longest, now() - self.down.since if self.down.state == 'J' else 0)
        assert idle < 3 * MS, 'the device cable was idle for %.2f ms' % (idle / MS)


async def plug_in(dut, name, addr=None):
    rand = rng('cross usb_break ' + name)
    spi = await reset(dut)
    b = Bench(dut, spi, rand)
    programs = asm.assemble_file(
        os.path.join(ROOT, 'programs', 'usb_break', 'usb_break.cham'), 0)
    b.program = next(p for p in programs if p.name == 'usb_break_down')
    b.pc.pause = True
    await b.write(usbbreak.setup(programs))
    b.down.longest, b.down.since = 0, now()     # the device is plugged in now
    await b.pc.bus_reset()
    b.pc.pause = False
    if addr is not None:
        await b.pc.set_address(addr)
        assert b.dev.addr == addr
    b.dev.log.clear()
    return b


def read_request(rand, size=None, asked=None, number=None):
    size = rand.choice((0, 1, 7, 8, 9, 16, 18, 24)) if size is None else size
    asked = rand.choice((size, size + 1, 64, max(1, size - 3))) if asked is None else asked
    return request(0xC0, rand.randrange(0x60) if number is None else number, size,
                   rand.randrange(65536), max(1, asked))


def write_request(rand, size=None):
    size = rand.choice((0, 1, 7, 8, 9, 16, 17)) if size is None else size
    return (request(0x40, rand.randrange(0x60), rand.randrange(65536), rand.randrange(65536), size),
            bytes(rand.choice((0, 0xFF, rand.randrange(256))) for _ in range(size)))


def expected(req):
    return payload(req)[:int.from_bytes(req[6:8], 'little')]


async def one_transfer(b):
    """A random control transfer. Both ends must agree on it."""
    if b.rand.random() < 0.5:
        req = read_request(b.rand)
        want, brought = expected(req), b''
        got = await b.pc.control(req)
    else:
        req, brought = write_request(b.rand)
        want = b''
        got = await b.pc.control(req, brought)
    assert got == want, (req.hex(), got, want)
    done = [e for e in b.dev.log if e[0] == 'done']
    assert done and done[-1] == ('done', req, brought), (req.hex(), brought, b.dev.log[-3:])


def reports(rand, count, sizes=(8,)):
    return [bytes(rand.choice((0, 0xFF, rand.randrange(256)))
                  for _ in range(rand.choice(sizes))) for _ in range(count)]


@cocotb.test()
async def cross_usb_break_transfers(dut):
    """Control transfers, with the computer's clock 1.5 % fast and the device's
    1.5 % slow (7.1.11). Each request reaches the device once and in order.
    Lengths around 8 bytes, a zero-length packet at the end (8.5.3.2), an early
    status stage (8.5.3.1), STALL, and requests that look like SET_ADDRESS."""
    b = await plug_in(dut, 'transfers')
    pc, dev, rand = b.pc, b.dev, b.rand
    pc.rate, dev.rate, dev.naks = 1.015, 0.985, (0, 1)
    addr = rand.randrange(1, 128)
    await pc.set_address(addr)
    assert dev.addr == addr
    want = [('setup', request(0, SET_ADDRESS, addr)), ('done', request(0, SET_ADDRESS, addr), b'')]
    for size, asked in ((18, 64), (8, 8), (8, 64), (3, 2)):
        req = read_request(rand, size, asked)
        assert await pc.control(req) == expected(req)
        want += [('setup', req), ('done', req, b'')]
    for size in (0, 1, 8, 9):
        req, body = write_request(rand, size)
        assert await pc.control(req, body) == b''
        want += [('setup', req), ('done', req, body)]
    # Number 5 of a vendor or of a class is not SET_ADDRESS, nor is reading.
    for kind in (0x40, 0x21, 0x01):
        req = request(kind, SET_ADDRESS, addr ^ 0x11)
        assert await pc.control(req) == b''
        want += [('setup', req), ('done', req, b'')]
    req = read_request(rand, 16, 64)
    assert await pc.control(req, early=1) == expected(req)[:8]
    want += [('setup', req), ('done', req, b'')]
    # STALL lasts until the next SETUP.
    for req in (request(0xC0, REFUSE, 8, 0, 8), request(0x40, REFUSE)):
        assert await pc.control(req) == 'stall'
        want += [('setup', req)]
        await one_transfer(b)
        want += dev.log[-2:]
    assert dev.log == want
    b.check()


@cocotb.test()
async def cross_usb_break_clocks(dut):
    """The other way round: a slow computer and a fast device, first with the
    shortest gaps and then with the longest (7.1.18), and an SE0 of 1.25 to
    1.5 us at the end of a packet."""
    b = await plug_in(dut, 'clocks')
    pc, dev, rand = b.pc, b.dev, b.rand
    pc.rate, dev.rate = 0.985, 1.015
    pc.eop = dev.eop = (1.88, 2.25)
    await pc.set_address(127)
    sent = []
    for gap in ((2, 2.05), (7.2, 7.4), (2, 7.4)):
        pc.gap = dev.gap = gap
        pc.nak_wait = (0, 1) if gap[1] < 3 else (0, 30)
        for body in (bytes(8), b'\xff' * 8, reports(rand, 1)[0]):
            dev.reports[1].append(body)
            sent.append(body)
            await one_transfer(b)
            await pc.collect(len(sent), wait=pc.nak_wait)
        assert pc.reports[1] == sent
    assert dev.taken[1] == sent
    b.check()


@cocotb.test()
async def cross_usb_break_skew(dut):
    """The two lines do not change at the same time: SE0 or SE1 in between.
    7.1.4 wants a receiver to take SE0 for up to 210 ns as a change of the data
    (TLST)."""
    b = await plug_in(dut, 'skew', 4)
    good = []
    for skew in (15, 30, 60, 120, 205):
        b.pc.skew = b.dev.skew = skew * 1000
        try:
            await one_transfer(b)
        except AssertionError as e:
            print('skew %d ns: %s' % (skew, e))
            break
        good.append(skew)
    assert good and good[-1] >= 205, good
    b.check()


@cocotb.test()
async def cross_usb_break_computer_errors(dut):
    """Every kind of packet on the computer's cable gets lost or damaged once
    (8.6). A damaged one gets no answer. An ACK that the chip misses: the
    computer goes on, so after the last data the status stage follows."""
    b = await plug_in(dut, 'computer errors')
    pc, dev, rand = b.pc, b.dev, b.rand
    # A lost status packet of SET_ADDRESS: the computer asks again at address 0.
    pc.faults.plan['answer'] += [None, None, 'damage', 'damage', 'damage', None]
    await pc.set_address(33)
    assert dev.addr == 33
    pc.faults.plan.clear()
    dev.log.clear()
    for name in ('token', 'data', 'answer', 'ack'):
        size = rand.choice((18, -9))
        if size:
            req, body = write_request(rand, 9) if size < 0 else (read_request(rand, 18, 18), b'')
            plan = pc.faults.some(name, (None, 'lose', 'damage'), 12)
            want = b'' if size < 0 else expected(req)
            assert await pc.control(req, body) == want, (name, size, plan)
            pc.faults.plan.clear()
            assert dev.log[-1] == ('done', req, body), (name, plan, dev.log[-3:])
    sent = []
    for name in ('token', 'answer', 'ack'):
        for what in (rand.choice(('lose', 'damage')),):
            new = reports(rand, 2, (0, 3, 8))
            dev.reports[1] += new
            sent += new
            pc.faults.some(name, (None, what), 5)
            for k, a in enumerate((None, what, None)):
                pc.faults.plan[name][k] = a
            await pc.collect(len(sent))
            assert pc.reports[1] == sent, (name, what)
    pc.faults.plan.clear()
    await one_transfer(b)
    assert dev.taken[1] == sent
    b.check()


@cocotb.test()
async def cross_usb_break_cut_packets(dut):
    """Tokens, data and ACKs that end too early, at any bit. The token that
    follows a few bit times later is heard. The random tests found this; the
    sweep was written after the firmware had been read."""
    b = await plug_in(dut, 'cut', 37)
    pc, dev, rand = b.pc, b.dev, b.rand
    pc.gap, missed = (2.1, 4), []
    dev.reports[1].append(b'\x5a' * 3)
    while (await pc.report()).pid == NAK:
        await bits(60)
    req = read_request(rand, 8, 8)
    cuts = ([(token(IN, pc.addr, 1), n) for n in rand.sample(range(1, 24), 6)]
            + [(token(SETUP, pc.addr, 0), n) for n in rand.sample(range(1, 24), 4)]
            + [(data(DATA0, req), n) for n in rand.sample(range(1, 88), 5)])
    for packet, n in cuts:
        if len(packet) > 24:
            await pc.send(token(SETUP, pc.addr, 0))
        await pc.send(packet[:n])
        if await pc.poll(pc.addr, 1) is None:
            missed.append((packet[:8], n))
        await bits(30)
    for n in range(1, 8):               # an ACK cut short: the report comes again
        dev.reports[1].append(bytes([n]))
        for _ in range(8):
            async with pc.lock:
                await pc.send(token(IN, pc.addr, 1))
                p = await pc.answer()
                if p.pid != NAK:
                    await pc.send(pid_bits(ACK)[:n])
            if p.pid != NAK:
                break
            await bits(80)
        again = await pc.poll(pc.addr, 1)
        if again != p and (again is None or again[:2] != p[:2]):
            missed.append(('ACK', n))
            await pc.poll(pc.addr, 1)
        await bits(30)
    pc.silences = 0
    assert not missed, missed
    await one_transfer(b)
    b.check()


@cocotb.test()
async def cross_usb_break_device_errors(dut):
    """The same on the device's cable, where the chip is the host: it tries
    again (8.6.1 and 8.6.2), and the data arrive once and in order."""
    b = await plug_in(dut, 'device errors', 34)
    pc, dev, rand = b.pc, b.dev, b.rand
    for name in ('hear token', 'hear data', 'hear handshake', 'say handshake', 'say data'):
        size = rand.choice((18, -9))
        if size:
            req, body = write_request(rand, 9) if size < 0 else (read_request(rand, 18, 18), b'')
            what = 'lose' if name[0] == 'h' else rand.choice(('lose', 'damage'))
            plan = dev.faults.some(name, (None, what), 7)
            for k, a in enumerate((None, what, None)):
                dev.faults.plan[name][k] = a
            want = b'' if size < 0 else expected(req)
            assert await pc.control(req, body) == want, (name, size, plan, dev.log[-3:])
            dev.faults.plan.clear()
            assert dev.log[-1] == ('done', req, body), (name, plan, dev.log[-3:])
    for name in ('hear token', 'hear data', 'say handshake'):   # a SETUP, twice
        dev.faults.plan[name] += [rand.choice(('lose', 'damage')) for _ in range(2)]
        await one_transfer(b)
    sent = []
    for name in ('hear token', 'hear handshake', 'say handshake', 'say data'):
        new = reports(rand, 2, (0, 3, 8))
        dev.reports[1] += new
        sent += new
        dev.faults.some(name, (None, 'lose', 'damage'), 5)
        for k, a in enumerate((None, 'lose', None)):
            dev.faults.plan[name][k] = a
        await pc.collect(len(sent))
        assert pc.reports[1] == sent, name
        dev.faults.plan.clear()
    await one_transfer(b)
    b.check(dev.faults.count)


@cocotb.test()
async def cross_usb_break_bad_reports(dut):
    """Two errors that random damage seldom makes, in reports of 8 bytes. After
    a bit that was not stuffed (7.1.9) the device keeps its address and sends
    the report again. After a wrong PID (8.3.1) the chip waits for the end of
    the packet, also when it has another question for the device."""
    b = await plug_in(dut, 'bad reports', 38)
    pc, dev, rand = b.pc, b.dev, b.rand
    pc.gap, sent = (2, 2.2), []
    for bad in (without_stuffing, without_pid):
        for plan in ([bad], [bad, bad], [None, bad]):
            new = [bytes(rand.randrange(1, 128) for _ in range(3)) + b'\xff' * 4
                   + bytes([rand.randrange(128)]) for _ in range(2)]
            dev.faults.plan['say data'] += plan
            dev.reports[1] += new
            sent += new
            await pc.collect(len(sent), wait=(0, 1))
            assert pc.reports[1] == sent, (bad.__name__, plan)
            assert not dev.faults.plan['say data']
        # Now the chip has a question for the device while the bad report comes.
        for _ in range(3):
            req = read_request(rand, 24, 24)
            await pc.setup(req)
            await bits(200)
            sent.append(bytes([rand.randrange(1, 128)]) + b'\xff' * 7)
            dev.faults.plan['say data'].append(bad)
            dev.reports[1].append(sent[-1])
            await pc.report(gap=2.1)
            assert (await pc.poll(pc.addr, 0, 2.1)).pid == NAK
            p = await pc.repeat(pc.poll, pc.addr, 0)
            assert p.body == expected(req)[:8], bad.__name__
            await pc.collect(len(sent))
            assert pc.reports[1] == sent, bad.__name__
        await one_transfer(b)
    b.check(dev.faults.count)


@cocotb.test()
async def cross_usb_break_setup_at_nak(dut):
    """A SETUP that the chip takes while the device answers NAK to a question of
    the transfer before. It has to reach the device. A long report goes first on
    the device's cable, so that the two meet."""
    b = await plug_in(dut, 'setup at NAK', 39)
    pc, dev, rand = b.pc, b.dev, b.rand
    pc.rate, dev.rate, dev.gap = 1.014, 0.986, (6, 7)
    sent = []
    for k in range(8):
        dev.naks = (9, 9)
        await pc.setup(read_request(rand, 24, 24))
        await bits(200)
        sent.append(b'\xff' * 8)
        dev.reports[1].append(sent[-1])
        await pc.report(gap=2.1)
        assert (await pc.poll(pc.addr, 0, 2.1)).pid == NAK
        dev.naks = (0, 0)
        req = read_request(rand, 24, 24)
        await pc.setup(req, 2.1 + k)
        p = await pc.repeat(pc.poll, pc.addr, 0)
        assert p.body == expected(req)[:8], 'the answer to the request before'
        await pc.collect(len(sent))
    await one_transfer(b)
    assert pc.reports[1] == sent
    b.check()


@cocotb.test()
async def cross_usb_break_new_setup(dut):
    """8.5.3: a device takes a SETUP at any time and drops what it did. The
    computer stops a transfer after some of its transactions, waits a little
    and starts another. Nothing of the old one may come out. The same with a
    poll of the report endpoint before the SETUP: that report is not lost."""
    b = await plug_in(dut, 'new setup', 35)
    pc, dev, rand = b.pc, b.dev, b.rand
    sent = []
    # The SETUP arrives while the old answer is on the device's cable, late
    # because a report went first.
    for _ in range(3):
        await pc.setup(read_request(rand, 24, 24))
        await bits(200)
        sent += reports(rand, 1)
        dev.reports[1].append(sent[-1])
        await pc.report()
        assert (await pc.poll(pc.addr, 0, 2.1)).pid == NAK
        req = read_request(rand, 24, 24)
        await pc.setup(req, 2.1 + rand.uniform(0, 12))
        p = await pc.repeat(pc.poll, pc.addr, 0)
        assert p.body == expected(req)[:8], 'the answer to the request before'
        await pc.collect(len(sent))
    for k in range(6):
        req, body = write_request(rand, 16) if k & 1 else (read_request(rand, 24, 24), b'')
        await pc.setup(req)
        for _ in range(rand.randrange(5)):
            await bits(rand.uniform(0, 50))
            if req[0] & 0x80:
                await pc.poll(pc.addr, 0)
            else:                       # the first data packet, NAKed or not
                await pc.give(OUT, pc.addr, 0, DATA1, body[:8])
        if k % 3 == 0:
            new = reports(rand, 1)[0]
            dev.reports[1].append(new)
            sent.append(new)
            await bits(rand.uniform(0, 30))
            await pc.report()
        await bits(rand.uniform(0, 150))
        await one_transfer(b)
    await pc.collect(len(sent))
    assert pc.reports[1] == sent
    b.check()


@cocotb.test()
async def cross_usb_break_half_transactions(dut):
    """8.7.2: a token whose data never come, and data that never get their ACK.
    The chip gives up after 16 to 18 bit times and hears what follows."""
    b = await plug_in(dut, 'half', 36)
    pc, dev, rand = b.pc, b.dev, b.rand
    req = read_request(rand, 8, 8)
    for gap in rand.sample((18, 19, 21, 24, 28, 33, 39, 46, 60, 90), 4):
        await pc.send(token(rand.choice((SETUP, OUT)), pc.addr, 0))
        await pc.setup(req, gap)
        while (await pc.report()).pid == NAK:       # until the chip has a report
            dev.reports[1] += [] if dev.reports[1] else [bytes([gap] * 8)]
            await bits(30)
        dev.reports[1].append(bytes([gap + 1] * 8))
        for _ in range(3):              # to the next one
            await pc.report()
            await bits(150)
        async with pc.lock:             # no ACK for this one
            await pc.send(token(IN, pc.addr, 1))
            await pc.answer()
        assert (await pc.give(SETUP, pc.addr, 0, DATA0, req, gap)).pid == ACK, gap
        await one_transfer(b)
    b.check()


@cocotb.test()
async def cross_usb_break_neighbors(dut):
    """Packets for other devices (8.3.2) get no answer and change nothing here:
    not the ACK that belongs to somebody else, not a SET_ADDRESS. An endpoint
    that the device does not have is silent."""
    b = await plug_in(dut, 'neighbors', 0x55)
    pc, dev, rand = b.pc, b.dev, b.rand

    async def others():
        addr = pc.addr ^ rand.choice((pc.addr, 1, 2, 4, 8, 16, 32, 64))
        ep = rand.randrange(2)
        async with pc.lock:
            what = rand.randrange(3)
            if what == 0:               # an answer there, which is not seen here
                await pc.send(token(IN, addr, ep))
                assert await pc.answer() is None, 'an answer for address %d' % addr
                await pc.send(pid_bits(ACK))
            else:
                await pc.send(token((SETUP, OUT)[what - 1], addr, 0))
                await pc.send(data(DATA0, request(0, SET_ADDRESS, 3)))
                assert await pc.answer() is None, 'an answer for address %d' % addr

    sent = reports(rand, 6)
    dev.reports[1] += sent
    while len(pc.reports[1]) < len(sent):
        # The chip's data get no ACK, and then somebody else's data do.
        pc.faults.plan['answer'].append(rand.choice((None, 'lose')))
        await pc.report()
        for _ in range(rand.randrange(3)):
            await others()
    assert pc.reports[1] == sent
    pc.faults.plan.clear()
    for _ in range(3):
        req = read_request(rand, 16, 16)
        await pc.setup(req)
        got, pid = b'', DATA1
        while len(got) < 16:
            await others()
            p = await pc.poll(pc.addr, 0)
            if p.pid == pid:
                got, pid = got + p.body, pid ^ FLIP
        assert got == expected(req)
        assert (await pc.repeat(pc.give, OUT, pc.addr, 0, DATA1, b'')).pid == ACK
    # Endpoint 3 does not exist.
    seen = [await pc.report(3) for _ in range(6) if not await bits(60)]
    assert not any(p and p.pid != NAK for p in seen), seen
    assert None in seen, 'the device is silent and the chip never is'
    pc.silences = 0
    dev.reports[1] += sent[:1]
    await pc.collect(len(sent) + 1)
    await one_transfer(b)
    b.check()


@cocotb.test()
async def cross_usb_break_two_endpoints(dut):
    """A device with two report endpoints. Each report comes out of its own
    endpoint, with its own data toggle, also when a breakpoint holds one."""
    b = await plug_in(dut, 'two endpoints', 5)
    pc, dev, rand = b.pc, b.dev, b.rand
    dev.endpoints = {1, 2}
    one, two = reports(rand, 7, (1, 8)), reports(rand, 4, (0, 4))
    dev.reports[1] += one
    dev.reports[2] += two
    await b.arm(2, 0, 0xFF)
    cocotb.start_soon(b.debugger())
    for n in range(200):
        await pc.report(rand.choice((1, 2)))
        await bits(rand.uniform(2, 60))
        if n % 25 == 9:
            await one_transfer(b)
        if len(pc.reports[1]) == len(one) and len(pc.reports[2]) == len(two):
            break
    assert (pc.reports[1], pc.reports[2]) == (one, two)
    want = [r for r in one + two if r[:1] == b'\xff']
    assert sorted(b.stops) == sorted(want)
    b.check()


@cocotb.test()
async def cross_usb_break_reset(dut):
    """A bus reset in the middle of anything (7.1.7.5): of a packet in either
    direction, of a transfer on the device's cable, right after SET_ADDRESS, at
    a stop. The device sees a reset too, and then both are at address 0."""
    b = await plug_in(dut, 'reset', 6)
    pc, dev, rand = b.pc, b.dev, b.rand
    await b.arm_all(3)

    async def work():
        while True:
            await pc.report()
            await one_transfer(b)

    for k in rand.sample(('work', 'work', 'stop', 'address'), 3):
        dev.reports[1].clear()
        dev.reports[1] += reports(rand, 2)
        if k == 'stop':
            while not b.stopped():
                await pc.report()
                await bits(40)
        elif k == 'address':
            assert await pc.control(request(0, SET_ADDRESS, 77)) == b''
        else:
            task = cocotb.start_soon(work())
            await bits(rand.uniform(10, 700))
            task.cancel()
        dev.reports[1].clear()
        seen = len(b.down.resets)
        b.down.killing = True
        length = rand.choice((200, 250, 300))
        await pc.bus_reset(length)
        b.down.killing = False
        assert len(b.down.resets) == seen + 1, 'the device saw %d resets' % (
            len(b.down.resets) - seen)
        seen = b.down.resets[-1][1] / 1e6
        # A packet on the device's cable ends first: up to 100 us.
        assert length - 130 < seen < length + 100, 'a reset of %d us became %.0f us' % (length, seen)
        assert dev.addr == 0
        dev.problems.clear()            # a transfer that the reset cut
        dev.log.clear()
        if b.stopped():                 # a stop that the reset took away
            await b.release()
        await one_transfer(b)
        await pc.set_address(rand.randrange(1, 128))
        await one_transfer(b)
        # A stop works as before, and the report after it is the new one.
        pc.reports.clear()
        new = reports(rand, 1)[0]
        dev.reports[1].append(new)
        task = cocotb.start_soon(pc.keep_polling())
        await b.wait_stop()
        assert await b.held() == new, k
        await b.release()
        await bits(500)
        pc.pause = True                 # after the poll that is under way
        await bits(300)
        task.cancel()
        pc.pause = False
        assert pc.reports[1] == [new], (k, pc.reports[1], new)
    b.check()


@cocotb.test()
async def cross_usb_break_reset_old_report(dut):
    """A report from before a bus reset never comes out after it, although the
    debugger, who cannot know of the reset, lets it go. The reset comes at a
    stop, and while the device sends the report, with a breakpoint and without.
    Written after the firmware had been read."""
    b = await plug_in(dut, 'old report', 6)
    pc, dev, rand = b.pc, b.dev, b.rand
    # The last one is the token itself: the reset takes the place of its end.
    for armed, wait in ((True, 400), (True, 70), (False, rand.uniform(45, 110)), (False, None)):
        await (b.arm_all(0) if armed else b.disarm(0))
        old, new = b'\x0d' * 8, reports(rand, 1)[0]
        dev.reports[1].append(old)
        if wait is None:
            await pc.cable.play(states(token(IN, pc.addr, 1))[:-3], BIT)
        else:
            assert (await pc.report()).pid == NAK
            await bits(wait)
        b.down.killing = True
        await pc.bus_reset()
        b.down.killing = False
        dev.problems.clear()
        dev.reports[1].clear()
        assert not pc.cable.packets[pc.cable.taken:], 'the chip spoke unasked'
        assert dev.addr == 0 and b.stopped() == armed, (armed, wait)
        if armed:
            await b.release()
        await pc.set_address(6)
        assert (await pc.report()).pid == NAK, 'a report from before the reset'
        await bits(100)
        dev.reports[1].append(new)
        pc.reports.clear()
        if armed:
            while not b.stopped():
                assert (await pc.report()).pid == NAK
                await bits(40)
            assert await b.held() == new
            await b.release()
        await pc.collect(1)
        assert pc.reports[1] == [new], (armed, wait)
    b.check()


@cocotb.test()
async def cross_usb_break_silence(dut):
    """A device that says nothing: the computer sees silence and not NAK for
    ever, and all works again when the device does. A STALL of the report
    endpoint passes, and the report after it."""
    b = await plug_in(dut, 'silence', 7)
    pc, dev, rand = b.pc, b.dev, b.rand
    assert await pc.control(request(0xC0, NO_ANSWER, 8, 0, 8)) == 'silence'
    await one_transfer(b)
    assert await pc.control(request(0x40, NO_ANSWER)) == 'silence'
    await one_transfer(b)
    dev.dead = True
    assert await pc.control(read_request(rand, 8, 8)) == 'silence'
    seen = [await pc.report() for _ in range(6) if not await bits(100)]
    assert None in seen
    dev.dead = False
    await bits(200)
    await one_transfer(b)
    pc.silences = 0
    sent = reports(rand, 2)
    dev.reports[1] += [sent[0], 'stall', sent[1]]
    await pc.collect(2)
    assert pc.reports[1] == sent and pc.stalls[1] == 1, pc.stalls
    b.check()


@cocotb.test()
async def cross_usb_break_stops(dut):
    """Four breakpoints at once, on short and empty reports too: a byte that is
    not there counts as 0, also after a longer report. The stops are the ones
    that the rules predict, the computer gets the edited reports, and control
    transfers pass at a stop."""
    b = await plug_in(dut, 'stops', 8)
    pc, dev, rand = b.pc, b.dev, b.rand
    rules = [(0, 0x02, 0x02), (2, 0x28, 0xFF), (7, 0x80, 0xC0), (5, 0, 0xFF)]
    for n, rule in enumerate(rules):
        await b.arm(n, *rule)

    def hits(r):
        return any((r + bytes(8))[i] & m == v for i, v, m in rules)

    def edit(r):
        return [(k, r[k] ^ 0xA5) for k in (0, len(r) - 1) if r and r[k] & 1]

    def edited(r):
        out = bytearray(r)
        for k, v in edit(r) if hits(r) else ():
            out[k] = v
        return bytes(out)

    sent = [b'\xff' * 8, b'', b'\xfd\xff\x28\xff\xff\xff\xff\x3f', b'\xfd' * 5, b'\xfd' * 8,
            b'\xfd\xfd\x28', b'\x02\0\x28\0\0\0\0\x80', b'\xfd\0\x29\0\0\1\0\x40']
    sent += reports(rand, 5, (0, 1, 2, 6, 8))
    dev.reports[1] += sent
    cocotb.start_soon(b.debugger(edit))
    polling = cocotb.start_soon(pc.keep_polling(wait=(10, 60)))
    while len(pc.reports[1]) < len(sent):
        assert now() < 14 * MS, (pc.reports[1], b.stops)
        await one_transfer(b)
        await bits(100)
    polling.cancel()
    assert b.stops == [r for r in sent if hits(r)]
    assert pc.reports[1] == [edited(r) for r in sent]
    assert dev.taken[1] == sent
    b.check()


@cocotb.test()
async def cross_usb_break_long_stop(dut):
    """A stop of 3.4 ms. The device never has 3 ms without traffic (7.1.7.6),
    the computer gets NAK for each poll, and the report after the stop waits.
    The computer polls every 0.4 ms, so the cable is quiet in between."""
    b = await plug_in(dut, 'long stop', 9)
    pc, dev, rand = b.pc, b.dev, b.rand
    sent = reports(rand, 2)
    dev.reports[1] += sent
    await b.arm_all(0)
    cocotb.start_soon(pc.keep_polling(wait=(590, 610)))
    await b.wait_stop()
    begin, polls, asked = now(), pc.polls[1], dev.asked[1]
    first = len(b.down.alive)
    await Timer(3400, 'us')
    times = [t for t, _ in b.down.alive[first:]]
    assert len(times) >= 2, '%d keep-alives' % len(times)
    assert all(0.9 * MS < y - x < 1.4 * MS for x, y in zip(times, times[1:])), times
    assert all(1.8 * BIT < n < 2.3 * BIT for _, n in b.down.alive), b.down.alive
    assert pc.polls[1] - polls >= 7 and not pc.reports[1] and dev.asked[1] == asked
    assert await b.held() == sent[0]
    await b.release([(3, 0x99)])
    await b.wait_stop(3000)
    assert await b.held() == sent[1]
    await b.release()
    while len(pc.reports[1]) < 2:
        assert now() - begin < 8 * MS
        await bits(100)
    assert pc.reports[1] == [sent[0][:3] + b'\x99' + sent[0][4:], sent[1]]
    b.check()


@cocotb.test()
async def cross_usb_break_idle(dut):
    """A computer that only sends its keep-alives. The device gets them too, so
    it does not go to sleep (7.1.7.6)."""
    b = await plug_in(dut, 'idle', 10)
    first = len(b.down.alive)
    await Timer(3500, 'us')
    b.check()
    assert len(b.down.alive) - first >= 3
    await one_transfer(b)
    b.check()


@cocotb.test()
async def cross_usb_break_rearm(dut):
    """Breakpoints change while reports run. The old and the new rule do not
    match them, so nothing stops, nothing is lost, and a rule that matches
    works at once."""
    b = await plug_in(dut, 'rearm', 11)
    pc, dev, rand = b.pc, b.dev, b.rand
    sent = [bytes([n + 1, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77]) for n in range(200)]
    dev.reports[1] += sent
    polling = cocotb.start_soon(pc.keep_polling(wait=(2, 20)))
    for n in range(36):
        slot, index = rand.randrange(4), rand.randrange(1, 8)
        if n % 3 == 2:
            await b.disarm(slot)
        else:                           # a byte or a mask that never fits
            await b.arm(slot, index, *rand.choice(((0xEE, 0xFF), (0x08, 0x08), (0x80, 0x80))))
        assert not b.stopped(), 'a stop without a match'
    done = len(pc.reports[1])
    assert done >= 5 and pc.reports[1] == sent[:done]
    await b.arm(1, 7, 0x70, 0xF0)
    await b.wait_stop()
    held = await b.held()
    await b.disarm(1)
    await b.release()
    stops = held[0]
    while len(pc.reports[1]) < stops + 3:
        await bits(50)
        assert now() < 20 * MS
    assert not b.stopped()
    polling.cancel()
    assert pc.reports[1] == sent[:len(pc.reports[1])]
    b.check()


@cocotb.test()
async def cross_usb_break_out_endpoint(dut):
    """A low-speed device can have an interrupt OUT endpoint (5.7.3). "Every
    request goes to the device" (README)."""
    b = await plug_in(dut, 'out endpoint', 12)
    pc, dev, rand = b.pc, b.dev, b.rand
    dev.endpoints, dev.naks = {1, 2}, (0, 1)
    sent, pid = reports(rand, 5, (0, 1, 8)), DATA0
    for body in sent:
        dev.reports[1].append(body)
        p = await pc.repeat(pc.give, OUT, pc.addr, 2, pid, body)
        assert p and p.pid == ACK
        pid ^= FLIP
        await pc.report()
        if rand.random() < 0.5:
            await one_transfer(b)
    await pc.collect(len(sent))
    assert dev.outs[2] == sent and pc.reports[1] == sent
    b.check()


@cocotb.test()
async def cross_usb_break_everything(dut):
    """Random traffic with 6 % faults on both cables, reports of all lengths, a
    breakpoint that holds some of them, and clocks off in random directions.
    Each transfer is whole, and the reports are complete and in order."""
    b = await plug_in(dut, 'everything', 13)
    pc, dev, rand = b.pc, b.dev, b.rand
    pc.rate, dev.rate = rand.uniform(0.985, 1.015), rand.uniform(0.985, 1.015)
    pc.gap = dev.gap = (2, 7.4)
    pc.eop = dev.eop = (1.88, 2.25)
    dev.naks = (0, 2)
    await b.arm(0, 0, 0x01, 0x01)
    pc.faults.rate = dev.faults.rate = 0.06
    pc.strikes = 10                     # faults add up over the NAKs of one packet
    sent = [bytes([n]) + r for n, r in enumerate(reports(rand, 7, (0, 1, 4, 7)))]
    dev.reports[1] += sent
    cocotb.start_soon(b.debugger(lambda r: [(0, r[0] | 0x80)], hold=(0, 150)))
    cocotb.start_soon(pc.keep_polling(wait=(5, 150)))
    for n in range(40):
        await one_transfer(b)
        if len(pc.reports[1]) >= len(sent) and n > 4:
            break
    pc.faults.rate = dev.faults.rate = 0
    end = now() + 3 * MS
    while len(pc.reports[1]) < len(sent):
        assert now() < end, pc.reports[1]
        await bits(100)
    assert pc.reports[1] == [bytes([r[0] | 0x80]) + r[1:] if r[0] & 1 else r for r in sent]
    # A report whose ACK the device missed stops twice, says the README.
    order = [r for k, r in enumerate(b.stops) if not k or r != b.stops[k - 1]]
    assert order == [r for r in sent if r[0] & 1]
    b.check(dev.faults.count)
