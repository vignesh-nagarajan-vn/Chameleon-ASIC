# SPDX-License-Identifier: Apache-2.0
"""A CAN node in Python for test_indep_can_chip.py, from ISO 11898-1.

Encoder, decoder and Node share nothing with programs/can or its first tests.
The decoder takes one bus level per bit time and is the judge: it says which
frames a node must acknowledge and which it must deliver.
"""

from collections import namedtuple

from cocotb.triggers import Event, First, Timer
from cocotb.utils import get_sim_time

Frame = namedtuple('Frame', 'ident ext rtr dlc data')

ARB, DATA, CRC, DEL, ACK, ADEL, EOF = 'arb', 'data', 'crc', 'del', 'ack', 'adel', 'eof'


def bits_of(v, n):
    return [(v >> (n - 1 - i)) & 1 for i in range(n)]


def crc15(bits):
    reg = 0
    for b in bits:
        top = reg >> 14 & 1
        reg = reg << 1 & 0x7FFF
        if top != b:
            reg ^= 0x4599
    return reg


def encode(f, srr=1, r1=0, r0=0, flip_crc=0):
    """[(level, field)] of a frame from SOF to the end of EOF, stuffed. The
    ACK slot is 1, as the sender leaves it."""
    if f.ext:
        arb = [0] + bits_of(f.ident >> 18, 11) + [srr, 1] + \
            bits_of(f.ident & 0x3FFFF, 18) + [f.rtr]
        ctl = [r1, r0]
    else:
        arb = [0] + bits_of(f.ident, 11) + [f.rtr]
        ctl = [0, r0]
    body = [(b, ARB) for b in arb]
    if not f.ext:
        body.append((0, ARB))        # IDE: a dominant bit wins against an extended frame
        ctl = ctl[1:]
    body += [(b, DATA) for b in ctl + bits_of(f.dlc, 4)]
    body += [(b, DATA) for x in f.data for b in bits_of(x, 8)]
    crc = crc15([b for b, _ in body]) ^ flip_crc
    body += [(b, CRC) for b in bits_of(crc, 15)]
    out, run, last = [], 0, None
    for b, field in body:
        out.append((b, field))
        run = run + 1 if b == last else 1
        last = b
        if run == 5:
            last, run = 1 - b, 1
            out.append((last, field))
    return out + [(1, DEL), (1, ACK), (1, ADEL)] + [(1, EOF)] * 7


class Decoder:
    """One frame, fed one bus level per bit from SOF on."""

    def __init__(self):
        self.state = 'run'      # 'done': deliver; 'error'
        self.why = ''
        self.body = []
        self.run, self.last = 0, None
        self.need = None        # bits before the CRC
        self.tail = None        # position after the last stuffed bit
        self.crc_ok = False
        self.frame = None

    @property
    def ack_next(self):
        return self.state == 'run' and self.tail == 1 and self.crc_ok

    def fail(self, why):
        self.state, self.why = 'error', why

    def feed(self, b):
        if self.state != 'run':
            return
        if self.tail is not None:
            return self.feed_tail(b)
        if self.run == 5:                   # this one is a stuff bit
            if b == self.last:
                return self.fail('stuff')
            self.last, self.run = b, 1
            if self.need and len(self.body) == self.need + 15:
                self.tail = 0
            return
        self.run = self.run + 1 if b == self.last else 1
        self.last = b
        self.body.append(b)
        self.header()
        if self.need and len(self.body) == self.need + 15:
            self.crc_ok = crc15(self.body[:self.need]) == self.num(self.need, 15)
            if self.run < 5:
                self.tail = 0

    def num(self, at, n):
        return int(''.join(map(str, self.body[at:at + n])), 2)

    def header(self):
        n = len(self.body)
        if self.need is None and n >= 19:
            ext = self.body[13]
            first = 39 if ext else 19
            if n == first:
                rtr = self.body[32 if ext else 12]
                dlc = self.num(first - 4, 4)
                count = 0 if rtr else min(dlc, 8)
                self.need = first + 8 * count
                ident = self.num(1, 11)
                if ext:
                    ident = ident << 18 | self.num(14, 18)
                self.frame = (ident, ext, rtr, dlc, first, count)

    def feed_tail(self, b):
        k = self.tail
        self.tail += 1
        if k == 0:
            if b == 0:
                self.fail('CRC delimiter')
        elif k == 1:
            pass                            # ACK slot: a receiver takes both
        elif k == 2:
            if b == 0:
                self.fail('ACK delimiter')
            elif not self.crc_ok:
                self.fail('CRC')
        elif b == 0 and k < 9:
            self.fail('EOF')
        elif k == 8:
            # Valid for a receiver after the last but one bit of EOF.
            ident, ext, rtr, dlc, first, count = self.frame
            data = bytes(self.num(first + 8 * i, 8) for i in range(count))
            self.frame = Frame(ident, ext, rtr, dlc, data)
            self.state = 'done'


def judge(stream):
    """What a receiver must do with a list of bus levels: the positions of
    the ACK slots it must drive and the frames it must deliver. A frame can
    start after 10 recessive bits (the ACK delimiter, EOF and two bits of
    intermission; a dominant third bit counts as SOF)."""
    acks, frames, why = [], [], []
    ones, dec = 10, None
    for i, b in enumerate(stream):
        if dec is None:
            if b == 0 and ones >= 10:
                dec = Decoder()
        if dec:
            if dec.ack_next:
                acks.append(i)
            dec.feed(b)
            if dec.state != 'run':
                if dec.state == 'done':
                    frames.append(dec.frame)
                else:
                    why.append(dec.why)
                dec = None
        ones = ones + 1 if b else 0
    return acks, frames, why


def now():
    return get_sim_time('ps')


class Node:
    """A CAN controller on net `net` of a Pads object: bit timing with hard
    sync and resync, arbitration, ACK, error flags, automatic retry."""

    def __init__(self, pads, net, name, bit_ps, sample=0.75, sjw=0.1):
        self.pads, self.net, self.name = pads, net, name
        self.T, self.sample, self.sjw = bit_ps, sample, sjw * bit_ps
        self.queue = []         # frames to send
        self.sent = []          # frames sent and acknowledged
        self.got = []           # frames received
        self.log = []           # ('lost' or 'error', reason, bit number)
        self.raw = []           # every received or sent frame, level by level
        self.starts = []        # time of every SOF seen
        self.ends = []          # time of every end of EOF
        self.ack = True
        self.mute = False       # unplugged: never drives the bus
        self.flags = True       # send error flags
        self.jam = None         # bit number of the next received frame to force to 0
        self.jammed = None      # when that bit started
        self.edge = Event()
        self.kick = Event()
        self.prev = 1
        pads.watch.append(self.saw)

    def saw(self, net, level):
        if net == self.net and level == 0:
            self.edge.set()

    def drive(self, level):
        self.pads.set(self.net, self.name, level or self.mute)

    def send(self, frame):
        self.queue.append(frame)
        self.kick.set()

    async def until(self, t):
        """Wait until t or a falling edge. True on an edge."""
        left = round(t - now())
        if left <= 0:
            return False
        self.edge.clear()
        await First(Timer(left, 'ps'), self.edge.wait())
        return self.edge.is_set()

    async def bit(self, out):
        """One bit time starting at self.t; returns the level sampled."""
        self.drive(out)
        synced = False
        point = self.t + self.sample * self.T
        end = self.t + self.T
        while now() < point - 1:
            if await self.until(point) and not synced and self.prev and out:
                e = min(now() - self.t, self.sjw)
                point, end, synced = point + e, end + e, True
        got = self.pads.level[self.net]
        self.prev = got
        while now() < end - 1:
            if await self.until(end) and not synced and self.prev and out:
                e = end - now()
                synced = True
                if e <= self.sjw:
                    end = now()
                else:
                    end -= self.sjw
        self.t = end
        return got

    async def idle(self, bits):
        """`bits` recessive bits in a row; a dominant one starts again."""
        n = 0
        while n < bits:
            n = n + 1 if await self.bit(1) else 0

    async def run(self):
        self.t = now()
        await self.idle(11)
        ready = True
        while True:
            if not (ready and self.queue):
                self.edge.clear()
                self.kick.clear()
                if self.pads.level[self.net] and not self.queue:
                    await First(self.edge.wait(), self.kick.wait())
            self.t = now()
            self.prev = 1
            await self.frame()

    async def frame(self):
        start = now()
        self.starts.append(start)
        tx = self.queue[0] if self.queue else None
        bits = encode(tx) if tx else None
        dec, i, acked, raw = Decoder(), 0, False, []
        while True:
            field = None
            if bits:
                out, field = bits[i]
            else:
                out = 0 if dec.ack_next and self.ack else 1
                if i == self.jam:
                    out, self.jam, self.jammed = 0, None, now()
            got = await self.bit(out)
            if i == 0 and got and not bits:
                self.starts.pop()
                return                       # a glitch, not a start of frame
            raw.append(got)
            dec.feed(got)
            i += 1
            if bits and field == ACK:
                acked = got == 0
                if not acked:
                    self.log.append(('error', 'no ACK', i))
                    break
            elif bits and got != out:
                if field == ARB and out == 1 and dec.state == 'run':
                    self.log.append(('lost', '', i - 1))
                    bits = None
                else:
                    self.log.append(('error', 'bit', i - 1))
                    break
            if dec.state == 'error':
                self.log.append(('error', dec.why, i - 1))
                break
            if dec.state == 'done':
                if bits:
                    if await self.bit(1) == 0:
                        self.log.append(('error', 'EOF', i))
                        break
                    self.sent.append(self.queue.pop(0))
                else:
                    self.got.append(dec.frame)
                    if await self.bit(1) == 0:      # overload
                        self.raw.append(raw)
                        await self.flag()
                        return
                self.raw.append(raw)
                self.ends.append(now())
                await self.intermission()
                return
        if self.flags:
            await self.flag()
        else:
            await self.idle(11)

    async def flag(self):
        for _ in range(6):
            await self.bit(0)
        await self.idle(8)
        await self.intermission()

    async def intermission(self):
        for _ in range(2):
            if await self.bit(1) == 0:
                self.log.append(('early', 'start in the intermission', 0))
                return await self.flag()            # overload frame
        # A dominant third bit is a start of frame, so stop listening early.
        self.edge.clear()
        self.drive(1)
        if self.pads.level[self.net]:
            await self.until(self.t + self.T)
