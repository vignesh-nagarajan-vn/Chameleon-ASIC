"""Microwire through the Tiny Tapeout pins (sealed list #7): the controller
program against a 93C46 model, and the EEPROM program against a bit-banged
controller. Both sides here are written from the usual 93C46 rules (README): DI is
sampled when SK rises, DO changes at most 500 ns after SK rises, a 0 comes
before D15, and DO shows READY or BUSY while CS is high after a write."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'microwire'
FOLDER = os.path.join(ROOT, 'programs', 'microwire')
CHANNELS = {'sk': 0, 'si': 1, 'so': 2, 'cs': 3}
SK, SI, SO, CS = 1, 2, 4, 8
NS = CLOCK_HZ / 1e9           # clocks per ns

READ, WRITE, ERASE = 2, 1, 3


def bits(value, n):
    return [(value >> (n - 1 - k)) & 1 for k in range(n)]


def command(op, addr, data=None):
    """Start bit, 2 opcode bits, 6 address bits and the data to write."""
    out = [1] + bits(op, 2) + bits(addr, 6)
    return out + (bits(data, 16) if data is not None else [])


EWDS, WRAL, ERAL, EWEN = 0x00, 0x10, 0x20, 0x30   # address field, opcode 00


def words(cmd, read=0, width=16, status=False, limit=1):
    """Host words of microwire_controller for one transaction."""
    header = (len(cmd) - 1) << 27 | limit << 16 | read << 8 | int(status) << 7 | (width - 1)
    return [header, sum(b << (31 - k) for k, b in enumerate(cmd))]


class Eeprom:
    """93C46 model, one step per clock. SO is None when released."""

    def __init__(self, seed, busy_ns=3000, dead=False):
        self.rng = random.Random(seed)
        self.mem = [self.rng.randrange(1 << 16) for _ in range(64)]
        self.unlocked, self.dead, self.busy_ns = False, dead, busy_ns
        self.now, self.busy_until, self.status = 0, 0, False
        self.last, self.bits, self.reply = 0, None, []
        self.so, self.pending = None, []

    def _so(self, value, ns):
        self.pending.append((self.now + ns * NS, value))

    def step(self, pins):
        self.now += 1
        rise = pins & ~self.last
        fall = self.last & ~pins
        self.last = pins
        if rise & CS:
            self.bits = []
            self.reply = []
            if self.status:
                self._so(0 if self.now < self.busy_until else 1, 400)
        if pins & CS and self.status and self.busy_until <= self.now and self.so == 0:
            self._so(1, 0)
        if fall & CS:
            self._execute()
            self.pending = []
            self._so(None, 100)
        if pins & CS and rise & SK:
            si = int(bool(pins & SI))
            if self.bits or si:
                self.status = False
                self.bits.append(si)
                if len(self.bits) == 9 and self.bits[1:3] == [1, 0]:
                    a = self._field(3, 9)
                    self.reply = [0] + [b for k in range(4) for b in bits(self.mem[(a + k) % 64], 16)]
                if self.reply:
                    self._so(self.reply.pop(0), self.rng.randrange(100, 500))
        while self.pending and self.pending[0][0] <= self.now:
            self.so = self.pending.pop(0)[1]
        return self.so

    def _field(self, a, b):
        return int(''.join(map(str, self.bits[a:b])), 2)

    def _execute(self):
        n = len(self.bits or [])
        if n < 9:
            return
        op, a = self._field(1, 3), self._field(3, 9)
        special = op == 0 and a & 0x30
        if op == 0 and special in (EWEN, EWDS):
            self.unlocked = special == EWEN
            return
        if op == READ or not self.unlocked or \
                n != (25 if op == WRITE or op == 0 and special == WRAL else 9):
            return
        where = range(64) if op == 0 else [a]
        for k in where:
            self.mem[k] = 0xFFFF if n == 9 else self._field(9, 25)
        self.status = True
        self.busy_until = self.now + (1e12 if self.dead else self.busy_ns * NS)


def edges(samples, mask, rising):
    return [k for k in range(1, len(samples))
            if bool(samples[k] & mask) == rising and bool(samples[k - 1] & mask) != rising]


def check_timing(samples):
    """The 93C46 limits for the controller side, on the pins."""
    ns = lambda n: n / NS                                       # noqa: E731
    up, down = edges(samples, SK, True), edges(samples, SK, False)
    assert len(up) == len(down)
    highs = [ns(b - a) for a, b in zip(up, down)]
    lows = [ns(b - a) for a, b in zip(down, up[1:])]
    periods = [ns(b - a) for a, b in zip(up, up[1:])]
    assert min(highs) >= 250 and min(lows) >= 250, (min(highs), min(lows))
    assert min(periods) >= 999, min(periods)                    # 1 MHz at most
    si = [k for k in range(1, len(samples)) if (samples[k] ^ samples[k - 1]) & SI]
    for k in up:
        assert samples[k] & CS
        before = [k - s for s in si if s <= k]
        after = [s - k for s in si if s > k]
        assert not before or ns(min(before)) >= 100             # tDIS
        assert not after or ns(min(after)) >= 20                # tDIH
    select, release = edges(samples, CS, True), edges(samples, CS, False)
    for k in select:
        assert not samples[k] & SK
        assert all(ns(u - k) >= 50 for u in up if u > k)        # tCSS
    for a, b in zip(release, select[1:]):
        assert ns(b - a) >= 250, ns(b - a)                      # tCS
    for k in release:
        assert not samples[k] & SK, 'CS fell while SK was high'
    return periods


def decoded(samples):
    """sigrok: the (SI bits, SO bits) of each command after its start bit,
    and the texts of the warnings and status annotations."""
    out = oracle.decode(SIGROK_ID, samples, CLOCK_HZ, CHANNELS)
    ann = oracle.decode(SIGROK_ID, samples, CLOCK_HZ, CHANNELS, annotations=True)
    packets = [([b.si for b in p], [b.so for b in p]) for _, _, p in out]
    starts = sum(a[0] == 0 for _, _, a in ann)
    return packets, starts, [a[1][0] for _, _, a in ann if a[0] in (3, 4, 5)]


def problems(samples, expected):
    """Compare sigrok's reading with [(command bits, words read)]."""
    packets, starts, notes = decoded(samples)
    bad = ['%s' % n for n in notes if n not in ('Busy', 'Ready')]
    if len(packets) != len(expected) or starts != len(expected):
        bad.append('%d packets, %d start bits' % (len(packets), starts))
    for k, ((si, so), (cmd, data)) in enumerate(zip(packets, expected)):
        n = len(cmd) - 1
        if si[:n] != cmd[1:]:
            bad.append('command %d' % k)
        got = so[n:]
        if data and so[n - 1]:
            bad.append('no 0 before D15 in %d' % k)
        if got != [b for w in data for b in bits(w, 16)]:
            bad.append('data %d' % k)
    return bad


async def controller(dut, transactions, model, pull=0, div=0x100, extra=0):
    """Run transactions on engine 0 against `model`. Returns the RX words and
    the samples. transactions: words() lists; extra: clocks to go on."""
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(FOLDER, 'microwire_controller.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), div, out_right=False, in_right=False,
                                   out_base=1, in_base=2, side_base=0))
    samples = []

    async def bus():
        while True:
            await FallingEdge(dut.clk)
            pins = int(dut.uo_out.value) & (SK | SI | CS)
            so = model.step(pins)
            so = pull if so is None else so
            spi._pin(2, so)
            samples.append(pins | so << 2)

    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 60)
    task = cocotb.start_soon(bus())
    queue = [w for t in transactions for w in t]
    expect = sum(((t[0] >> 8) & 0xFF) + ((t[0] >> 7) & 1) for t in transactions)
    got = []
    idle = 0
    while queue or len(got) < expect or idle < 3:
        status = (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0]
        room, level = 2 - (status & 3), (status >> 2) & 3
        if level:
            got += await spi.read(host.engine_addr(0, host.RX_FIFO), level)
        if room and queue:
            await spi.write(host.engine_addr(0, host.TX_FIFO), queue[:room])
            queue = queue[room:]
        elif not queue:
            idle += 1
    await ClockCycles(dut.clk, 1200 + extra)
    task.cancel()
    return got, samples


@cocotb.test(skip=oracle is None)
async def chip_microwire_controller(dut):
    """EWEN, writes with a status check, reads (also of two words), erase and
    a locked write, all queued, against the model. SO is pulled down."""
    rng = random.Random(7)
    model = Eeprom(1)
    before = list(model.mem)
    a, b = rng.sample(range(63), 2)
    d = rng.randrange(1 << 16) | 0x8001
    todo = [(command(0, EWEN), 0, False),
            (command(WRITE, a, d), 0, True),
            (command(READ, a), 2, False),
            (command(ERASE, b), 0, True),
            (command(READ, b), 1, False),
            (command(0, EWDS), 0, False),
            (command(WRITE, a, d ^ 0xFFFF), 0, False),
            (command(READ, a), 1, False)]
    got, samples = await controller(
        dut, [words(c, r, status=s) for c, r, s in todo], model)
    want = {**{k: v for k, v in enumerate(before)}, a: d, b: 0xFFFF}
    assert model.mem == [want[k] for k in range(64)]
    assert [w & 4 for w in (got[0], got[3])] == [0, 0], 'device ready'
    reads = [got[1], got[2], got[4], got[5]]
    assert reads == [d, want[a + 1], 0xFFFF, d], [hex(w) for w in got]
    expected = [(command(0, EWEN), []), (command(WRITE, a, d), []),
                (command(READ, a), [d, want[a + 1]]), (command(ERASE, b), []),
                (command(READ, b), [0xFFFF]), (command(0, EWDS), []),
                (command(WRITE, a, d ^ 0xFFFF), []), (command(READ, a), [d])]
    assert problems(samples, expected) == []
    assert decoded(samples)[2] == ['Busy', 'Ready'] * 2
    periods = check_timing(samples)
    assert min(periods) < 1001, 'nominal 1 MHz'


@cocotb.test(skip=oracle is None)
async def chip_microwire_controller_busy_limit(dut):
    """A device that stays busy: the status word says so after the limit, and
    the next command still goes out. SO is pulled up and 8-bit reads work."""
    model = Eeprom(2, dead=True)
    model.unlocked = True
    todo = [words(command(ERASE, 5), status=True, limit=0),
            words(command(READ, 9), 2, width=8)]
    got, samples = await controller(dut, todo, model, pull=1)
    assert got[0] & 4, 'time limit not reported'
    assert got[1:] == [model.mem[9] >> 8, model.mem[9] & 0xFF]
    assert problems(samples, [(command(ERASE, 5), []),
                              (command(READ, 9), [model.mem[9]])]) == []
    check_timing(samples)


@cocotb.test(skip=oracle is None)
async def chip_microwire_eeprom(dut):
    """The chip as the 93C46: all seven instructions at 1 MHz with random
    addresses and data, a write cut short, locked writes, and READY or BUSY."""
    rng = random.Random(46)
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(FOLDER, 'microwire_eeprom.cham'))[0]
    mem = [rng.randrange(1 << 16) for _ in range(64)]
    base = prog.base + len(prog.words) - 1
    await spi.write(prog.base, prog.words)
    await spi.write(base, mem)
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(prog.config(), 0x100, out_right=False, in_right=False,
                                   out_base=2, in_base=1))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 60)
    samples, driven = [], []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            oe = (int(dut.uio_oe.value) >> 2) & 1
            so = (int(dut.uio_out.value) >> 2) & 1 if oe else 0
            driven.append(oe)
            samples.append(spi.ui & (SK | SI | CS) | so << 2)

    task = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 20)
    expected = []

    async def transfer(cmd, read=0, gap=16):
        """One selection. SI changes when SK falls; SO is read 500 ns after
        SK rises (tPD). Returns the dummy bit and the words read."""
        spi._pin(3, 1)
        await ClockCycles(dut.clk, 6)
        got = []
        for bit in list(cmd) + [0] * (16 * read):
            spi._pin(1, bit)
            await ClockCycles(dut.clk, 30)
            spi._pin(0, 1)
            await ClockCycles(dut.clk, 30)
            got.append(samples[-1] >> 2 & 1)
            spi._pin(0, 0)
        spi._pin(1, 0)
        await ClockCycles(dut.clk, 15)
        spi._pin(3, 0)
        await ClockCycles(dut.clk, gap)
        value = [int(''.join(map(str, got[len(cmd) + 16 * k:len(cmd) + 16 * k + 16])), 2)
                 for k in range(read)]
        expected.append((list(cmd), value))
        return got[len(cmd) - 1], value

    async def read(addr):
        assert await transfer(command(READ, addr), 1) == (0, [mem[addr]]), addr

    async def status():
        """SO 500 ns after CS rises, without a clock."""
        spi._pin(3, 1)
        await ClockCycles(dut.clk, 30)
        assert driven[-1], 'no status on SO'
        value = samples[-1] >> 2 & 1
        await ClockCycles(dut.clk, 10)
        spi._pin(3, 0)
        await ClockCycles(dut.clk, 30)
        assert not driven[-1], 'SO still driven after CS fell'
        return value

    a, b, c = rng.sample(range(64), 3)
    await transfer(command(WRITE, a, mem[a] ^ 0xFFFF))      # locked at power-up
    await read(a)
    await transfer(command(0, EWEN | 5))
    mem[a] = rng.randrange(1 << 16)
    await transfer(command(WRITE, a, mem[a]))
    assert await status() == 1
    await read(a)
    await transfer(command(WRITE, b, mem[b] ^ 0xFFFF)[:-1])  # cut short: no write
    await read(b)
    mem[c] = 0xFFFF
    await transfer(command(ERASE, c))
    await read(c)
    fill = rng.randrange(1 << 16)
    mem = [fill] * 64
    await transfer(command(0, WRAL, fill))
    assert await status() == 0, 'busy while it fills'
    await ClockCycles(dut.clk, 1700)
    assert await status() == 1
    await read(rng.randrange(64))
    await transfer(command(0, ERAL))
    await ClockCycles(dut.clk, 1800)
    mem = [0xFFFF] * 64
    await read(63)
    await transfer(command(0, EWDS))
    await transfer(command(WRITE, 0, 0))
    await read(0)
    await ClockCycles(dut.clk, 60)
    task.cancel()
    assert problems(samples, expected) == []
    # SO is pulled down, so each status reads busy until the chip drives it.
    assert decoded(samples)[2] == ['Busy', 'Ready', 'Busy', 'Busy', 'Ready']
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_STOP])
    assert await spi.read(base, 64) == mem


@cocotb.test(skip=oracle is None)
async def chip_microwire_negative(dut):
    """The checks can fail: a flipped SI bit, a flipped SO bit, a lost clock
    and a lost start bit in the recording are all reported."""
    model = Eeprom(3)
    cmd, data = command(READ, 0x15), [model.mem[0x15]]
    _, samples = await controller(dut, [words(cmd, 1)], model)
    assert problems(samples, [(cmd, data)]) == []
    up, down = edges(samples, SK, True), edges(samples, SK, False)

    def corrupt(k, mask):
        out = list(samples)
        for i in range(down[k - 1] if k else up[0] - 10, up[k + 1] - 1):
            out[i] ^= mask
        return problems(out, [(cmd, data)])

    assert 'command 0' in corrupt(4, SI)
    assert 'data 0' in corrupt(12, SO)
    assert 'no 0 before D15 in 0' in corrupt(8, SO)
    assert corrupt(0, SI), 'lost start bit'
    lost = list(samples)
    for i in range(up[5], down[5]):
        lost[i] &= ~SK
    assert problems(lost, [(cmd, data)]), 'lost clock'
