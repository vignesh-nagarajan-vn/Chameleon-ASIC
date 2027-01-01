"""Plays one set of programs on the chip (RTL, Icarus) with one SPI host and a device on each wire.

link_measure.py starts it: $LINK_JOB names a JSON file with the run, $LINK_OUT the file for the
results. The host and the devices touch only the pins of the chip. This file does not judge: it
writes down the words, the output pads and the status bits.

All clocks count from the moment at which all engines have been started. The run has:

    setup     [[address, [word, ...]], ...]  write frames before the engines start
    programs  one entry per engine, in the order of the engines:
        name, in, out     pad of each line: 0-4 is ui_in, 5-12 is uio (in); 0-5 is uo_out, 6-13 is uio (out)
        device, data      the device on its wire and what it sends (classes below), or null
        skew              clocks that the host waits before it starts this engine
        begin             clock at which the device begins
        tx                [[word, clocks, frame], ...] words of the host. `clocks`: the take of this word comes at
                          most so long after the take of the one before, if it is there. `frame`: a frame begins
        release           clock from which the host may send
        period            {"tx": clocks, "rx": clocks} from word to word, for the host that knows the deadlines
        lag               clocks from the end of a word on the wire until it is surely in the RX FIFO
        wire_takes        the device decides when the program takes a host word
        timed, background this program needs no FIFO_STATUS; all its work may wait
    host      "asking", "timed" or "edf"
    favour    number of the program that gets a turn after every other one, or null
    stop      clock after which no frame begins
    tail      clocks after the last word
    last      the run ends here at the latest
    early     end soon after the first wrong word that the host reads
"""

import json
import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer, ValueChange
from cocotb.utils import get_sim_time

PS = 16_666                     # 60 MHz, as in test/test.py
LATE = 2000                     # ps after the clock edge at which inputs change
HALF, HOLD, HIGH = 6, 6, 4      # clocks: half a period of SCK, last fall of SCK to CS_N high, CS_N high
CS_N, SCK, MOSI, MISO = 7, 6, 5, 7
ENGINE, CONTROL, TX_FIFO, RX_FIFO, FIFO_STATUS = 0x1000, 0x08, 0x20, 0x21, 0x22
HOST_STATUS, IRQ_STATUS = 0x1407, 0x1405
TAKEN = 16                      # clocks after a push at which a waiting program has surely taken the word


class Pins:
    """The pins, with a time axis in clocks."""

    def __init__(self, dut):
        self.dut, self.ui, self.uio, self.zero = dut, 1 << CS_N, 0, 0
        self.outs, self.pads, self.listen = 0, [], []

    def now(self):
        return int(get_sim_time('ps') - self.zero) // PS

    async def until(self, clock):
        wait = self.zero + round(clock) * PS + LATE - get_sim_time('ps')
        if wait > 0:
            await Timer(wait, unit='ps')

    async def reset(self, high):
        """`high`: input pads that rest at 1."""
        dut = self.dut
        for pad in high:
            self.drive(pad, 1)
        dut.ui_in.value, dut.uio_in.value, dut.rst_n.value = self.ui, self.uio, 0
        for _ in range(10):
            await RisingEdge(dut.clk)
        self.zero = get_sim_time('ps')
        await self.until(0)
        dut.rst_n.value = 1
        await self.until(10)

    def spi(self, bit, v):
        self.ui = self.ui | 1 << bit if v else self.ui & ~(1 << bit)
        self.dut.ui_in.value = self.ui

    def drive(self, pad, v):
        """An input pad: 0 to 4 is ui_in, 5 to 12 is uio."""
        if pad < 5:
            self.spi(pad, v)
        else:
            self.uio = self.uio | 1 << pad - 5 if v else self.uio & ~(1 << pad - 5)
            self.dut.uio_in.value = self.uio

    def level(self, pad):
        """An output pad: 0 to 5 is uo_out, 6 to 13 is uio."""
        return self.outs >> pad & 1

    def note(self):
        dut = self.dut
        new = int(dut.uo_out.value) & 63 | int(dut.uio_out.value) << 6
        if new != self.outs:
            old, self.outs = self.outs, new
            self.pads.append([self.now(), new])
            for f in self.listen:
                f(old, new)

    async def watch(self, signal):
        while True:
            await ValueChange(signal)
            await ReadOnly()
            self.note()


# ------------------------------------------------------------------ devices

class Device:
    """A device on the wire of one program. `sent`: [[clock, word]] when a whole word was on the wire.
    `seen`: the same for words that the device received. `takes`: clocks at which the program takes a host word,
    for a program whose wire decides that."""

    high = ()                   # lines that rest at 1

    def __init__(self, pins, p):
        self.pins, self.p, self.data = pins, p, p.get('data') or {}
        self.sent, self.seen, self.takes = [], [], []
        self.words = list(self.data.get('words', ()))
        self.stop = None

    def put(self, line, v):
        self.pins.drive(self.p['in'][str(line)], v)

    def get(self, line):
        return self.pins.level(self.p['out'][str(line)])

    def done(self, word):
        self.sent.append([self.pins.now(), word])

    def over(self):
        return not self.words or self.stop is not None and self.pins.now() > self.stop


class Serial(Device):
    """A UART sender that never rests. data: bit (clocks), full (bits until the program has the whole byte)."""
    high = (0,)

    async def run(self, t):
        bit, full = self.data['bit'], self.data['full']
        while not self.over():
            b = self.words.pop(0)
            for k, v in enumerate([0] + [b >> i & 1 for i in range(8)] + [1]):
                await self.pins.until(t + k * bit)
                self.put(0, v)
                if k == int(full):
                    await self.pins.until(t + full * bit)
                    self.done(b)
            t += 10 * bit


class Dmx(Device):
    """A DMX512 controller without gaps between slots. data: bit, brk, mab (clocks), packet (slots)."""
    high = (0,)

    async def level(self, v, n):
        await self.pins.until(self.t)
        self.put(0, v)
        self.t += n

    async def run(self, t):
        d, self.t = self.data, t
        while not self.over():
            await self.level(0, d['brk'])
            await self.level(1, d['mab'])
            for k in range(d['packet']):
                if self.over():
                    break
                b = self.words.pop(0)
                for v in [0] + [b >> i & 1 for i in range(8)]:
                    await self.level(v, d['bit'])
                await self.level(1, 2 * d['bit'])
                await self.pins.until(self.t - d['bit'])
                self.done(b | k << 9)


class Dac(Device):
    """A controller of the TLC5620: 1 MHz, DATA right only around the falling edge of CLK. data: frame (clocks)."""
    high = (2, 3)

    async def run(self, t):
        pins = self.pins
        while not self.over():
            cmd = self.words.pop(0)
            for k in range(11):
                b, c = cmd >> 10 - k & 1, t + 60 * k
                await pins.until(c)
                self.put(1, not b)
                self.put(0, 1)
                await pins.until(c + 27)
                self.put(1, b)
                await pins.until(c + 30)
                self.put(0, 0)
                await pins.until(c + 34)
                self.put(1, not b)
            await pins.until(t + 680)
            self.put(2, 0)
            self.done(1 << 14 | cmd << 3 | 4)
            await pins.until(t + 695)
            self.put(2, 1)
            t += self.data['frame']


class SpiController(Device):
    """One long selection in mode 0. data: half (clocks)."""
    high = (3,)

    async def run(self, t):
        pins, half = self.pins, self.data['half']
        await pins.until(t)
        self.put(3, 0)
        self.takes.append(round(t) + 20)
        t += 80
        while not self.over():
            b, r = self.words.pop(0), 0
            for k in range(7, -1, -1):
                await pins.until(t)
                self.put(1, b >> k & 1)
                self.put(0, 0)
                if k == 7 and self.sent:
                    self.takes.append(round(t) + 24)
                await pins.until(t + half)
                self.put(0, 1)
                r = r << 1 | self.get(2)
                t += 2 * half
            self.done(b)
            self.seen.append([pins.now(), r])
        await pins.until(t)
        self.put(0, 0)


class I2sController(Device):
    """SCK, WS and SD for i2s_target, which does not send here. data: half, bits. WS and SD move when SCK falls."""

    async def run(self, t):
        pins, half, n = self.pins, self.data['half'], self.data['bits']
        plan = [(0, 5, 0, False), (1, n, 0, False)]     # the chip has to wait for the left word behind these
        side = 0
        while plan:
            ws, count, w, real = plan.pop(0)
            if not plan and not self.over():
                plan.append((side, n, self.words.pop(0), True))
                side ^= 1
            after = plan[0][0] if plan else 1 - ws
            for i in range(count):
                await pins.until(t)
                self.put(0, 0)
                self.put(1, ws if i < count - 1 else after)
                self.put(2, w >> count - 1 - i & 1)
                await pins.until(t + half)
                self.put(0, 1)
                t += 2 * half
            if real:
                self.done(w)


class Codec(Device):
    """A part that the chip clocks: it reads a mark at the rising edge of the clock and sends the first bit of a word
    behind the next falling edge. Lines of the chip: 0 clock, 1 mark, 2 its data. data: bits, kind (i2s or tdm), line."""

    def __init__(self, pins, p):
        super().__init__(pins, p)
        self.bits, self.word, self.got, self.mark, self.live = [], None, [], True, False
        self.a, self.b = (1 << p['out'][k] for k in '01')
        pins.listen.append(self.edge)

    def edge(self, old, new):
        rise, fall = new & ~old & self.a, old & ~new & self.a
        if rise:
            mark = bool(new & self.b)
            begins = mark != self.mark if self.data['kind'] == 'i2s' else mark
            self.mark = mark
            if self.live:
                self.got.append(self.get(2))
            last = self.live and not self.bits
            if last:
                self.done(self.word)
                self.seen.append([self.pins.now(), int(''.join(map(str, self.got)), 2)])
                self.takes.append(self.pins.now())
                self.got = []
            if last or begins and not self.live:
                self.live = True
                self.word = self.words.pop(0) if self.words else 0
                n = self.data['bits']
                self.bits = [self.word >> n - 1 - k & 1 for k in range(n)]
        if fall and self.live and self.bits:
            cocotb.start_soon(self.move(self.pins.now() + 2, self.bits.pop(0)))

    async def move(self, clock, v):
        await self.pins.until(clock)
        self.put(self.data['line'], v)

    async def run(self, t):
        pass


DEVICES = {c.__name__: c for c in (Serial, Dmx, Dac, SpiController, I2sController, Codec)}


# ------------------------------------------------------------------ the host

class Flow:
    """What the host knows of the words of one engine. It learns levels from FIFO_STATUS, or works them out: for TX from
    its own pushes and `clocks`, for RX from the device (only the host `edf`)."""

    def __init__(self, host, e, p, device):
        self.host, self.e, self.p, self.device = host, e, p, device
        self.tx, self.pushed, self.taken, self.got = p['tx'], [], [], []
        self.base = ENGINE + 0x40 * e
        self.wrong = False

    def ready(self):
        """May the host send the next word now?"""
        k, now = len(self.pushed), self.host.pins.now()
        if k >= len(self.tx) or now < self.p['release']:
            return False
        return not (self.tx[k][2] and now > self.host.stop)

    def push(self, clock):
        """The word is in the FIFO at this clock. Notes the latest clock at which it is taken if all is on time."""
        k = len(self.pushed)
        self.pushed.append([clock, self.tx[k][0]])
        self.taken.append(max(self.taken[-1] + self.tx[k][1] if k else 0, clock + TAKEN))

    def level(self):
        """Words in the TX FIFO as the host works it out."""
        now = self.host.pins.now()
        if self.p.get('wire_takes'):
            return max(0, len(self.pushed) - sum(t < now for t in self.device.takes))
        return sum(t > now for t in self.taken[-3:])

    def waiting(self):
        """Words in the RX FIFO as the device tells it. At most two can be there."""
        now = self.host.pins.now() - self.p['lag']
        sent = self.device.sent if self.device else []
        return min(2, sum(t <= now for t, _ in sent[len(self.got):]))

    def due(self):
        """[(clock at which it is too late, way)] for the work that can be done now."""
        res, now, period = [], self.host.pins.now(), self.p['period']
        if period.get('rx') and self.waiting():
            n = self.waiting()
            last = self.device.sent[len(self.got) + n - 1][0] + self.p['lag']
            res.append((last + period['rx'] * (3 - n), 'rx'))
        if self.tx and self.ready() and self.level() < 2:
            if self.p.get('wire_takes'):
                last = [t for t in self.device.takes if t < now]
                res.append(((last[-1] if last else 0) + period['tx'] * (self.level() + 1), 'tx'))
            else:
                res.append((self.taken[-1] + self.tx[len(self.pushed)][1] if self.pushed else now, 'tx'))
        return res


class Host:
    """An SPI host at 5 MHz. Each frame is as long as link.py says."""

    def __init__(self, pins, job, devices):
        self.pins, self.job, self.stop = pins, job, job['stop']
        self.flows = [Flow(self, e, p, d) for e, (p, d) in enumerate(zip(job['programs'], devices))]
        self.busy, self.frames, self.next = 0, 0, 0
        self.asked = None

    async def byte(self, b):
        pins, got = self.pins, 0
        for k in range(7, -1, -1):
            pins.spi(MOSI, b >> k & 1)
            await pins.until(self.t + HALF)
            got = got << 1 | int(pins.dut.uo_out.value) >> MISO & 1
            pins.spi(SCK, 1)
            self.t += 2 * HALF
            await pins.until(self.t)
            pins.spi(SCK, 0)
        return got

    async def begin(self, command, addr):
        self.t = self.begun = self.pins.now()
        self.pins.spi(CS_N, 0)
        for b in (command, addr >> 8, addr & 255):
            await self.byte(b)
        if command == 2:
            await self.byte(0)

    async def word(self, w=0):
        got = 0
        for s in (24, 16, 8, 0):
            got = got << 8 | await self.byte(w >> s & 255)
        return got

    async def end(self):
        await self.pins.until(self.t + HOLD)
        self.pins.spi(CS_N, 1)
        await self.pins.until(self.t + HOLD + HIGH)
        self.busy += self.pins.now() - self.begun
        self.frames += 1

    async def write(self, addr, words):
        await self.begin(1, addr)
        for w in words:
            await self.word(w)
        await self.end()

    async def read(self, addr, n=1):
        await self.begin(2, addr)
        res = [await self.word() for _ in range(n)]
        await self.end()
        return res

    async def send(self, f, room):
        """One write frame with up to `room` words."""
        n = 0
        while n < room and f.ready():
            if not n:
                await self.begin(1, f.base + TX_FIFO)
            await self.word(f.tx[len(f.pushed)][0])
            f.push(self.pins.now())
            n += 1
        if n:
            await self.end()

    async def take(self, f, n):
        if n:
            words = await self.read(f.base + RX_FIFO, n)
            f.got += [[self.pins.now(), w] for w in words]

    async def status(self, f):
        """(room in the TX FIFO, words in the RX FIFO)"""
        v = (await self.read(f.base + FIFO_STATUS))[0]
        return 2 - (v & 3), v >> 2 & 3

    async def turn(self, f, timed):
        if timed and f.p['timed']:
            room, n = 2 - f.level(), 0
        else:
            room, n = await self.status(f)
        await self.send(f, room)
        await self.take(f, n)

    async def may_wait(self, flows):
        """One frame for work that may wait: a look at one program, or the transfer that the last look allows."""
        if self.asked:
            f, room, n = self.asked
            self.asked = None
            if room and f.ready():
                return await self.send(f, room)
            if n:
                return await self.take(f, n)
        f = flows[self.next % len(flows)]
        self.next += 1
        self.asked = (f, *await self.status(f))

    async def rounds(self):
        """The two hosts of link.py: in turn, or one program after every other turn."""
        timed, favour = self.job['host'] == 'timed', self.job['favour']
        rest = [f for f in self.flows if f.p['background']]
        turns = [lambda f=f: self.turn(f, timed) for e, f in enumerate(self.flows) if not f.p['background'] and e != favour]
        if rest:
            turns.append(lambda: self.may_wait(rest))
        while True:
            t = self.pins.now()
            for go in turns:
                if favour is not None:
                    await self.turn(self.flows[favour], timed)
                await go()
            if self.pins.now() == t:
                await self.pins.until(t + 4)
            yield

    async def earliest(self):
        """Earliest deadline first. This host knows the levels and the deadlines without asking."""
        while True:
            due = [(c, e, way) for e, f in enumerate(self.flows) for c, way in f.due()]
            if due:
                _, e, way = min(due)
                f = self.flows[e]
                if way == 'tx':
                    await self.send(f, 2 - f.level())
                else:
                    await self.take(f, f.waiting())
            else:
                await self.pins.until(self.pins.now() + 4)
            yield

    def wrong(self):
        """Has a word turned out wrong? Only to end a run early; link_measure.py judges."""
        for f in self.flows:
            if not f.device:
                continue
            k = len(f.got) - 1
            if k >= 0 and k < len(f.device.sent) and f.got[k][1] != f.device.sent[k][1]:
                f.wrong = True
        return any(f.wrong for f in self.flows)

    async def serve(self):
        job, pins = self.job, self.pins
        end, last, moved = job['last'], 0, 0
        async for _ in self.earliest() if job['host'] == 'edf' else self.rounds():
            now = pins.now()
            count = sum(len(f.pushed) for f in self.flows)
            if count != last:
                last, moved = count, now
            if now > max(job['stop'], moved) + job['tail']:
                break
            if job['early'] and self.wrong():
                end = min(end, now + 4000)
            if now > end:
                break


@cocotb.test()
async def link(dut):
    with open(os.environ['LINK_JOB'], encoding='utf-8') as f:
        job = json.load(f)
    dut.ena.value = 1
    cocotb.start_soon(Clock(dut.clk, PS, unit='ps').start())
    pins = Pins(dut)
    devices = [DEVICES[p['device']](pins, p) if p.get('device') else None for p in job['programs']]
    await pins.reset([p['in'][str(k)] for p, d in zip(job['programs'], devices) if d for k in d.high])
    host = Host(pins, job, devices)
    for addr, words in job['setup']:
        await host.write(addr, words)
    for e, p in enumerate(job['programs']):
        await pins.until(pins.now() + p['skew'])
        await host.write(ENGINE + 0x40 * e + CONTROL, [1])
    watch = [cocotb.start_soon(pins.watch(s)) for s in (dut.uo_out, dut.uio_out)]
    pins.outs = int(dut.uo_out.value) & 63 | int(dut.uio_out.value) << 6
    pins.pads = [[0, pins.outs]]
    pins.zero += pins.now() * PS        # the clocks of the job count from here
    host.busy = host.frames = 0
    for p, d in zip(job['programs'], devices):
        if d:
            d.stop = job['stop']
            cocotb.start_soon(d.run(p['begin']))
    await host.serve()
    end, busy, count = pins.now(), host.busy, host.frames
    overflow = (await host.read(IRQ_STATUS))[0] >> 8 & 15
    left = []
    for f in host.flows:        # what is left in the FIFOs
        _, n = await host.status(f)
        await host.take(f, n)
        left.append(n)
    drop = (await host.read(HOST_STATUS))[0]
    for t in watch:
        t.cancel()
    with open(os.environ['LINK_OUT'], 'w', encoding='utf-8') as f:
        json.dump({'pads': pins.pads, 'end': end, 'busy': busy, 'frames': count, 'left': left,
                   'overflow': overflow, 'host_status': drop,
                   'programs': [{'pushed': f.pushed, 'got': f.got, 'sent': f.device.sent if f.device else [],
                                 'seen': f.device.seen if f.device else []} for f in host.flows]}, f)
