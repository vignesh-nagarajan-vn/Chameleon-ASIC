"""AVR XMEGA PDI through the chip pins: the programmer and the target's
physical layer, at 1 MHz (sealed list #33)."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'avr_pdi'
STEP = 2                                    # clocks per sample
RATE = CLOCK_HZ / STEP
US = RATE / 1e6
E = 1                                       # engine 1: uio[0] CLK, uio[1] DATA
KEY = [0xFF, 0x88, 0xD8, 0xCD, 0x45, 0xAB, 0x89, 0x12]
NO_ANSWER = 0xFFFFFFFF
BREAK = [0] * 12 + [1]
LINK_ON, LINK_OFF = 0x400, 0x800


def frame(byte, bad_parity=False):
    bits = [byte >> k & 1 for k in range(8)]
    return [0] + bits + [sum(bits) % 2 ^ int(bad_parity), 1, 1]


def number(bits):
    return sum(b << k for k, b in enumerate(bits))


def line_word(bits, receive=0):
    """TX word of pdi_programmer."""
    assert 1 <= len(bits) <= 19 and bits[-1] == 1
    return len(bits) - 1 | receive << 5 | number(bits) << 13


def command(data, receive=0):
    return [line_word(frame(b), receive if k == len(data) - 1 else 0)
            for k, b in enumerate(data)]


def answer(word):
    """RX word -> byte, or None for a wrong parity or stop bit."""
    byte = word & 0xFF
    return byte if word >> 9 == 1 and bin(byte).count('1') % 2 == word >> 8 & 1 else None


def sigrok(samples):
    """(commands, parity errors): the decoder's text for every instruction."""
    out = oracle.decode(SIGROK_ID, samples, RATE, {'reset': 0, 'data': 1}, annotations=True)
    return ([t[0] for _, _, (a, t) in out if a == 14],
            [(s, e) for s, e, (a, t) in out if a == 4])


async def load(dut, name, div):
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'avr_pdi', name + '.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.xbar_in_addr(E),
                    [host.input_selects([host.in_pin_uio(0), host.in_pin_uio(1)])])
    await spi.write(host.engine_addr(E, host.CFG0),
                    host.cfg_words(prog.config(), div, out_base=1, in_base=1))
    return spi


class Xmega:
    """The device, as in the XMEGA AU manual: enable sequence, frames, guard time
    and the eight instructions on a small memory. step() gets one bus sample
    and returns the level it drives on DATA, or None."""

    GUARD = [128, 64, 32, 16, 8, 4, 2, 0]

    def __init__(self):
        self.enabled, self.high, self.clocks = False, 0, 0
        self.memory, self.regs, self.pointer = {}, {0: 0x02, 1: 0, 2: 0}, 0
        self.bits, self.request, self.key, self.repeat = [], [], None, 0
        self.queue, self.drive, self.clk, self.breaks = [], None, 0, 0
        self.bad_parity = False              # spoil the next answer
        self.zeros = 0
        self.driven = None                   # sample where the chip took DATA

    def step(self, clk, data):
        if not self.enabled:
            # DATA high for 1 us with RESET high, then 16 clocks.
            if clk and data and not self.clocks:
                self.high += 1
            if clk and not self.clk and self.high > US:
                self.clocks = self.clocks + 1 if data else 0
                self.enabled = self.clocks == 16
        elif clk and not self.clk:
            if not self.queue and self.drive is None:
                self.receive(data)
        elif not clk and self.clk:
            if self.queue:
                bit = self.queue.pop(0)
                self.drive = bit if bit != 'idle' else None
            else:
                self.drive = None
        self.clk = clk
        return self.drive

    def receive(self, bit):
        self.zeros = 0 if bit else self.zeros + 1
        if self.zeros == 12:
            self.breaks += 1
            self.bits, self.request, self.repeat = [], [], 0
            return
        if self.zeros > 12 or not self.bits and bit:
            return
        self.bits.append(bit)
        if len(self.bits) == 12:
            bits, self.bits = self.bits, []
            if sum(bits[1:10]) % 2 == 0 and bits[10:] == [1, 1]:
                self.request.append(number(bits[1:9]))
                self.execute()

    def reply(self, data):
        self.queue = ['idle'] * (2 + self.GUARD[self.regs[2] & 7])
        for b in data:
            self.queue += frame(b, self.bad_parity)
        self.bad_parity = False

    def execute(self):
        op, args = self.request[0], self.request[1:]
        kind, a, n = op >> 5, (op >> 2 & 3) + 1, (op & 3) + 1
        value = int.from_bytes(bytes(args), 'little')
        times = 1
        if kind == 0:                        # LDS
            if len(args) < a:
                return
            self.reply([self.memory.get(value + k, 0) for k in range(n)])
        elif kind == 2:                      # STS
            if len(args) < a + n:
                return
            base = int.from_bytes(bytes(args[:a]), 'little')
            self.memory.update({base + k: b for k, b in enumerate(args[a:])})
        elif kind == 1:                      # LD *(ptr++)
            assert op >> 2 & 3 == 1
            times += self.repeat
            self.reply([self.memory.get(self.pointer + k, 0) for k in range(n * times)])
            self.pointer += n * times
            self.repeat = 0
        elif kind == 3:                      # ST ptr or ST *(ptr++)
            if op >> 2 & 3 == 2:
                if len(args) < n:
                    return
                self.pointer = value
            else:
                if len(args) < n * (1 + self.repeat):
                    return
                for b in args:
                    self.memory[self.pointer] = b
                    self.pointer += 1
                self.repeat = 0
        elif kind == 4:                      # LDCS
            self.reply([self.regs[op & 15]])
        elif kind == 6:                      # STCS
            if not args:
                return
            self.regs[op & 15] = args[0]
        elif kind == 5:                      # REPEAT
            if len(args) < n:
                return
            self.repeat = value
        elif kind == 7:                      # KEY
            if len(args) < 8:
                return
            self.key = args
        self.request = []


async def start_programmer(dut):
    spi = await load(dut, 'pdi_programmer', 0x3C0)
    device, samples = Xmega(), []

    async def bus():
        drive = None
        while True:
            await ClockCycles(dut.clk, STEP, rising=False)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            clk = out & 1 if oe & 1 else 1
            mine = out >> 1 & 1 if oe & 2 else None
            if mine is not None and device.driven is None:
                device.driven = len(samples)
            assert mine is None or drive is None or mine == drive, 'both sides drive DATA'
            data = mine if mine is not None else drive if drive is not None else 1
            dut.uio_in.value = clk | data << 1
            samples.append(clk | data << 1)
            drive = device.step(clk, data)

    cocotb.start_soon(bus())
    await spi.write(host.engine_addr(E, host.CONTROL), [host.CTRL_START])
    return spi, device, samples


async def talk(spi, words, receive=0):
    """Queue the words and collect `receive` RX words."""
    got, words = [], list(words)
    while words or len(got) < receive:
        status = (await spi.read(host.engine_addr(E, host.FIFO_STATUS)))[0]
        if status >> 2 & 3:
            got += await spi.read(host.engine_addr(E, host.RX_FIFO), status >> 2 & 3)
            if got[-1] == NO_ANSWER:
                break
        room = 2 - (status & 3)
        if words and room:
            await spi.write(host.engine_addr(E, host.TX_FIFO), words[:room])
            words = words[room:]
    return got


def edges(samples, pin, level):
    return [k for k in range(1, len(samples))
            if samples[k] >> pin & 1 == level != samples[k - 1] >> pin & 1]


def check_bus(samples, chip_changes=None):
    """1 MHz clock without a stop, and DATA steady around each rising edge."""
    falls, rises = edges(samples, 0, 0), edges(samples, 0, 1)
    rises = [r for r in rises if r > falls[0]]
    data = set(edges(samples, 1, 0) + edges(samples, 1, 1))
    for r in rises:
        assert not any(k in data for k in range(r - round(0.15 * US), r + round(0.3 * US))), \
            'DATA moved near the rising edge'
    periods = [(b - a) / US for a, b in zip(falls, falls[1:])]
    assert all(0.96 < p < 1.04 or p > 1.04 for p in periods), 'CLK too fast'
    return falls, periods


@cocotb.test(skip=oracle is None)
async def chip_avr_pdi_programmer(dut):
    """All eight instructions on a device model: enable, status, guard time,
    key, direct and indirect access with REPEAT, and two BREAKs."""
    spi, device, samples = await start_programmer(dut)
    rng = random.Random(33)
    want = []

    async def run(data, receive=0):
        got = await talk(spi, command(data, receive), receive)
        return [answer(w) for w in got]

    assert await run([0x80], 1) == [0x02]                   # LDCS status, guard 130 bits
    assert device.enabled
    want += ['LDCS status 0x02']
    assert await run([0xC2, 0x04]) == []                    # STCS ctrl: guard 10 bits
    await run([0xE0] + KEY)
    want += ['STCS ctrl 0x04', 'KEY 0x1289ab45cdd888ff']
    addr, value = rng.randrange(1 << 32), rng.randrange(1 << 16)
    a, v = list(addr.to_bytes(4, 'little')), list(value.to_bytes(2, 'little'))
    await run([0x4D] + a + v)                               # STS a4, i2
    assert await run([0x0D] + a, 2) == v                    # LDS a4, m2
    want += ['STS 0x%08x 0x%04x' % (addr, value), 'LDS 0x%08x 0x%04x' % (addr, value)]
    assert device.key == KEY
    block = [rng.randrange(256) for _ in range(3)] + [0x00]
    base = rng.randrange(1 << 16)
    ptr = [0x69] + list(base.to_bytes(2, 'little'))         # ST ptr, i2
    await run(ptr + [0xA0, 3, 0x64] + block)                # REPEAT 3, ST *(ptr++) i1
    assert await run(ptr + [0xA0, 3, 0x24], 4) == block     # REPEAT 3, LD *(ptr++) m1
    items = ' '.join('0x%02x' % b for b in block)
    want += ['ST ptr 0x%04x' % base, 'REPEAT 0x03', 'ST *(ptr++) ' + items,
             'ST ptr 0x%04x' % base, 'REPEAT 0x03', 'LD *(ptr++) ' + items]
    assert [device.memory[base + k] for k in range(4)] == block
    # A BREAK in the middle of an STS, a second one, then a normal command.
    await run([0x4D, 0x11])
    await talk(spi, [line_word(BREAK), line_word(BREAK), line_word([1] * 16)])
    assert await run([0x82], 1) == [0x04]
    assert device.breaks == 2
    await ClockCycles(dut.clk, 200)
    got, parity = sigrok(samples)
    # Sigrok counts 11 zeros as a BREAK and takes the twelfth for a start bit,
    # so it sees a broken frame after each BREAK, and none before.
    assert [g for g in got if 'BREAK' not in g] == want + ['LDCS ctrl 0x04']
    assert sum('BREAK' in g for g in got) == 2
    breaks = [s for s, _, (a, _) in oracle.decode(
        SIGROK_ID, samples, RATE, {'reset': 0, 'data': 1}, annotations=True) if a == 7]
    assert len(parity) == 2 and len(breaks) == 2 and parity[0][0] > breaks[0]

    falls, periods = check_bus(samples)
    assert max(periods) < 100, 'CLK stopped: the device would leave PDI'
    # RESET and DATA high for more than 1 us, then 16 clocks before a start bit.
    assert (falls[0] - device.driven) / US > 1
    assert all(s == 3 for s in samples[device.driven:falls[0]])
    assert edges(samples, 1, 0)[0] > falls[16]
    # The idle bits in front of each frame, up to the BREAK: 3 between two
    # queued frames, and never less than the guard time after an answer.
    line = [samples[k] >> 1 & 1 for k in edges(samples, 0, 1) if falls[0] < k < breaks[0]]
    gaps, k = [], 0
    while 0 in line[k:]:
        start = line.index(0, k)
        gaps.append(start - k)
        k = start + 12
    assert min(gaps[1:]) == 0 and gaps[1] >= 130 and gaps.count(3) >= 10, gaps

    # The end of the session: CLK stays high and DATA is free.
    await talk(spi, [line_word([1], 255)])
    await ClockCycles(dut.clk, 1000)
    assert int(dut.uio_out.value) & 1 and int(dut.uio_oe.value) & 3 == 1
    assert all(s & 1 for s in samples[-200:])


@cocotb.test(skip=oracle is None)
async def chip_avr_pdi_programmer_negative(dut):
    """A wrong parity bit in each direction: the answer is refused, and the
    device ignores the request, which ends in the no-answer word. Sigrok
    reports both, and the next command works."""
    spi, device, samples = await start_programmer(dut)
    await talk(spi, command([0xC2, 0x05]))
    device.bad_parity = True
    got = await talk(spi, command([0x80], 1), 1)
    assert got[0] & 0xFF == 0x02 and answer(got[0]) is None
    assert await talk(spi, [line_word(frame(0x82, bad_parity=True), 1)], 1) == [NO_ANSWER]
    assert [answer(w) for w in await talk(spi, command([0x82], 1), 1)] == [0x05]
    await ClockCycles(dut.clk, 200)
    got, parity = sigrok(samples)
    assert len(parity) == 2
    assert got[0] == 'STCS ctrl 0x05' and 'LDCS status 0x02' not in got


class Programmer:
    """A programmer on uio[1:0] at 1 MHz. CLK runs all the time while `on`;
    `out` holds the line bits to send, None for a bit with DATA free."""

    def __init__(self, dut):
        self.dut, self.out, self.on, self.samples = dut, [], False, []
        self.seen, self.bits, self.drive = [], [], 1
        cocotb.start_soon(self.run())

    async def half(self, clk):
        for _ in range(15):
            await ClockCycles(self.dut.clk, STEP, rising=False)
            oe = int(self.dut.uio_oe.value) >> 1 & 1
            theirs = int(self.dut.uio_out.value) >> 1 & 1 if oe else None
            assert theirs is None or self.drive is None or theirs == self.drive, \
                'both sides drive DATA'
            assert not int(self.dut.uio_oe.value) & 1, 'the target drives CLK'
            data = next((v for v in (self.drive, theirs) if v is not None), 1)
            self.dut.uio_in.value = clk | data << 1
            self.samples.append(clk | data << 1)
        return data

    async def run(self):
        while True:
            if not self.on:
                await self.half(1)
                continue
            self.drive = self.out.pop(0) if self.out else self.idle
            await self.half(0)
            bit = await self.half(1)
            if self.drive is None and (self.bits or not bit):
                self.bits.append(bit)
                if len(self.bits) == 12:
                    self.seen.append(self.bits)
                    self.bits = []

    idle = 1

    async def drained(self, extra=3):
        while self.out:
            await ClockCycles(self.dut.clk, 30)
        await ClockCycles(self.dut.clk, 60 * extra)


async def start_target(dut):
    spi = await load(dut, 'pdi_target', 0x100)
    dut.uio_in.value = 3
    programmer = Programmer(dut)
    await spi.write(host.engine_addr(E, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 120)
    return spi, programmer


async def heard(spi, count):
    got = []
    for _ in range(12):
        level = (await spi.read(host.engine_addr(E, host.FIFO_STATUS)))[0] >> 2 & 3
        got += await spi.read(host.engine_addr(E, host.RX_FIFO), level) if level else []
        if len(got) >= count:
            break
    return got


def received(byte):
    return number(frame(byte)[1:11])


@cocotb.test(skip=oracle is None)
async def chip_avr_pdi_target(dut):
    """The chip as the device: link on, requests without a gap, one-byte and
    two-byte answers, BREAK, and link off when CLK stops."""
    spi, prog = await start_target(dut)
    prog.out = [1] * 17
    prog.on = True
    await prog.drained()
    assert await heard(spi, 1) == [LINK_ON]
    rng = random.Random(8)
    want = []
    for reg in (0, 2):                                      # LDCS
        value = rng.randrange(256)
        prog.out = frame(0x80 | reg)
        prog.idle = None                                    # DATA free afterwards
        await prog.drained()
        assert await heard(spi, 1) == [received(0x80 | reg)]
        await spi.write(host.engine_addr(E, host.TX_FIFO), [number(frame(value))])
        await ClockCycles(dut.clk, 60 * 17)
        assert prog.seen.pop() == frame(value) and not prog.seen
        assert not int(dut.uio_oe.value) & 2, 'DATA is free after the answer'
        prog.idle = 1
        want.append('LDCS %s 0x%02x' % ({0: 'status', 2: 'ctrl'}[reg], value))
    addr, value = rng.randrange(256), rng.randrange(1 << 16)
    prog.out = frame(0x01) + frame(addr)                    # LDS a1, m2, no gap
    prog.idle = None
    await prog.drained()
    assert await heard(spi, 2) == [received(0x01), received(addr)]
    data = [value & 255, value >> 8]
    await spi.write(host.engine_addr(E, host.TX_FIFO), [number(frame(b)) for b in data])
    start = len(prog.samples)
    await ClockCycles(dut.clk, 60 * 29)
    assert prog.seen == [frame(b) for b in data]
    lows = [k for k in edges(prog.samples, 1, 0) if k >= start]
    assert lows, 'no answer'
    want.append('LDS 0x%02x 0x%04x' % (addr, value))
    prog.idle = 1
    prog.out = [1] + BREAK + [1] * 16
    await prog.drained()
    assert await heard(spi, 1) == [0]
    prog.out = frame(0xC1) + frame(0x59)
    await prog.drained()
    assert await heard(spi, 2) == [received(0xC1), received(0x59)]
    want += ['BREAK', 'STCS reset 0x59']
    got, parity = sigrok(prog.samples)
    assert got == want and len(parity) == 1                 # the BREAK's twelfth bit
    check_bus(prog.samples)

    prog.on = False                                         # CLK stops
    await ClockCycles(dut.clk, round(70 * CLOCK_HZ / 1e6))
    assert not (await spi.read(host.engine_addr(E, host.FIFO_STATUS)))[0] >> 2 & 3
    assert await heard(spi, 1) == [LINK_OFF]                # after 100 us
    prog.out = frame(0x80)                                  # the link is off
    prog.on = True
    await prog.drained(extra=20)
    assert await heard(spi, 1) == [LINK_ON]                 # and the frame is lost


@cocotb.test(skip=oracle is None)
async def chip_avr_pdi_target_negative(dut):
    """A wrong parity bit and a missing stop bit from the programmer reach the
    host as such, sigrok reports them, and a short enable sequence is no
    link."""
    spi, prog = await start_target(dut)
    prog.out = [1] * 12 + [0] + [1] * 12
    prog.on = True
    prog.idle = 0
    await prog.drained(extra=1)
    assert await heard(spi, 1) == [], 'the link is on after 12 clocks'
    prog.idle = 1
    prog.out = [1] * 17
    await prog.drained()
    assert await heard(spi, 1) == [LINK_ON]
    clean = len(prog.samples)
    prog.out = frame(0xC2, bad_parity=True) + [1] * 3
    await prog.drained()
    (word,) = await heard(spi, 1)
    assert word & 0xFF == 0xC2 and answer(word) is None
    prog.out = frame(0xC3)[:10] + [0, 1, 1, 1]
    await prog.drained()
    (word,) = await heard(spi, 1)
    assert word & 0xFF == 0xC3 and word >> 9 == 0 and answer(word) is None
    prog.out = frame(0xC2)
    await prog.drained()
    (word,) = await heard(spi, 1)
    assert answer(word) == 0xC2
    out = oracle.decode(SIGROK_ID, prog.samples[clean - 60:], RATE, {'reset': 0, 'data': 1},
                        annotations=True)
    assert [t[0] for _, _, (a, t) in out if a in (4, 6)] == ['Parity error', 'Stop bit error']
