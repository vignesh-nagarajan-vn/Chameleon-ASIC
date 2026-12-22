"""SLE 4432 / SLE 4442 memory card reader through the Tiny Tapeout pins
(sealed list #29), against a card model written from the Siemens data sheet
07.95.

Engine 1 drives uio[0] CLK, uio[1] I/O (open drain) and uio[2] RST. The card
model checks the data sheet's AC times. The answer-to-reset runs at the
card's real 50 kHz, the longer sessions at 8 times that rate with every time
divided by 8."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'sle44xx'
PROGRAM = os.path.join(ROOT, 'programs', 'sle44xx', 'sle44xx_reader.cham')
DIV = 0x2580                         # 37.5: one tick is 2.5 us
US = CLOCK_HZ / 1e6
CLK, IO, RST = 1, 2, 4
ATR_ROW, CMD_ROW, OUT_ROW, PROC_ROW, INTR_ROW = 9, 10, 11, 12, 1
RESET, BREAK_ATR, BREAK_CMD = 1 << 16, 1 << 17, 1 << 24
READ, READ_SEC, READ_PROT, UPDATE, UPDATE_SEC, COMPARE = 0x30, 0x31, 0x34, 0x38, 0x39, 0x33


class Card:
    """An SLE 4442. step() gets the lines once per sample and returns True
    when the card pulls I/O low."""

    def __init__(self, unit, seed=4442, busy=12):
        rng = random.Random(seed)
        self.unit = unit                       # samples per data sheet us
        self.main = [rng.randrange(256) for _ in range(256)]
        self.main[:4] = [0xA2, 0x13, 0x10, 0x91]
        self.psc = [0x12, 0x34, 0x56]
        self.errors = 7                        # error counter bits
        self.open = self.compared = 0
        self.busy = busy                       # clocks of a write
        self.mode, self.out, self.bits, self.left = 'idle', [], [], 0
        self.low, self.due = False, None       # I/O driver and pending change
        self.last, self.t, self.at = None, 0, {}
        self.rst_clk = self.host_io_t = False

    def need(self, name, since, us):
        got = (self.t - self.at.get(since, -1e9)) / self.unit
        assert got > us - 1.5 / self.unit, '%s: %.2f us, at least %g' % (name, got, us)

    def drive(self, low):
        self.due = (self.t + round(2.2 * self.unit), low)       # valid in 2.5 us

    def step(self, lines, host_low):
        self.t += 1
        if self.due and self.t >= self.due[0]:
            self.low, self.due = self.due[1], None
        prev, self.last = self.last, lines
        if prev is None:
            return self.low
        up, down = lines & ~prev, prev & ~lines
        clk, rst = lines & CLK, lines & RST
        if up & RST:
            assert not clk, 'RST rose while CLK was high'
            self.mode, self.out, self.low, self.due = 'reset', [], False, None
            self.rst_clk = False
            self.at['rst_up'] = self.t
        if down & RST:
            self.need('t18 RST high', 'rst_up', 5)
            self.at['rst_down'] = self.t
            if self.rst_clk:
                self.need('t12 RST high', 'rst_up', 20)
                self.need('t11', 'clk_down', 4)
                self.send(self.main[:4])
                self.next_bit()
            else:
                self.mode = 'idle'
        if up & CLK:
            self.need('t16 CLK low', 'clk_down', 9)
            self.need('t14', 'rst_down', 4)
            self.need('t4 I/O setup', 'io', 1)
            self.at['clk_up'] = self.t
            if rst:
                self.need('t10', 'rst_up', 4)
                self.rst_clk = True
            elif self.mode == 'command':
                self.bits.append(int(bool(lines & IO)))
        if down & CLK:
            self.need('t15 CLK high', 'clk_up', 9)
            self.need('t3', 'io', 4) if self.at.get('io', -1) > self.at.get('clk_up', 0) else None
            self.at['clk_down'] = self.t
            if self.mode == 'out':
                self.next_bit()
            elif self.mode == 'busy':
                self.left -= 1
                self.drive(self.left > 0)
                if self.left <= 0:
                    self.mode = 'idle'
        if (up | down) & IO:
            by_card = self.low != getattr(self, 'was_low', False)
            if clk and not rst and self.mode in ('idle', 'command'):
                if down & IO:
                    self.need('t1 I/O high', 'io', 10)
                    self.need('t2', 'clk_up', 4)
                    self.mode, self.bits = 'command', []
                else:
                    self.need('t6', 'clk_up', 4)
                    self.execute()
            elif not by_card:
                self.need('t5 I/O hold', 'clk_down', 1)
            self.at['io'] = self.t
        self.was_low = self.low
        if self.mode in ('out', 'busy'):
            assert not host_low, 'the reader drives I/O while the card sends'
        return self.low

    def send(self, data):
        self.mode = 'out'
        self.out = [b >> i & 1 for b in data for i in range(8)]

    def next_bit(self):
        if self.out:
            self.drive(not self.out.pop(0))
        else:
            self.drive(False)
            self.mode = 'idle'

    def execute(self):
        """A stop condition: 24 bits and the additional clock pulse."""
        bits, self.bits = self.bits, []
        fail = len(bits) != 25
        ctrl, addr, data = (sum(b << i for i, b in enumerate(bits[k:k + 8]))
                            for k in (0, 8, 16))
        sec = [self.errors] + (self.psc if self.open else [0, 0, 0])
        if not fail and ctrl == READ:
            return self.send(self.main[addr:])
        if not fail and ctrl == READ_SEC:
            return self.send(sec)
        if not fail and ctrl == READ_PROT:
            return self.send([0xFF, 0xFF, 0xF0, 0x0F])
        if ctrl == COMPARE and not fail:
            fail = addr != self.compared + 1 or data != self.psc[addr - 1]
            self.compared = 0 if fail else addr
            self.open = self.open or self.compared == 3
        elif ctrl == UPDATE_SEC and addr == 0 and not fail:
            fail = not self.open and data & ~self.errors & 7 != 0
            if not fail:
                self.errors, self.compared = data & 7, 0
        elif ctrl == UPDATE and not fail and self.open:
            self.main[addr] = data
        else:
            fail = True
        self.mode, self.left = 'busy', 3 if fail else self.busy


class Bench:
    def __init__(self, dut, spi, speed):
        self.dut, self.spi = dut, spi
        self.step = 8 if speed == 1 else 2     # clocks per sample
        self.speed, self.samples = speed, []
        self.card = Card(US / speed / self.step)

    async def start(self):
        prog = asm.assemble_file(PROGRAM)[0]
        await self.spi.write(prog.base, prog.words)
        await self.spi.write(host.engine_addr(1, host.CFG0),
                             host.cfg_words(prog.config(), DIV // self.speed, side_base=0,
                                            out_base=1, in_base=1))
        await self.spi.write(host.xbar_in_addr(1),
                             [host.input_selects([None, host.in_pin_uio(1)])])
        self.dut.uio_in.value = IO
        await self.spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
        await ClockCycles(self.dut.clk, 600)         # the pins are set
        cocotb.start_soon(self.bus())

    async def bus(self):
        low = False
        while True:
            await ClockCycles(self.dut.clk, self.step, rising=False)
            out, oe = int(self.dut.uio_out.value), int(self.dut.uio_oe.value)
            assert oe & (CLK | RST) == CLK | RST and not out & oe & IO
            lines = (out & (CLK | RST)) | (0 if oe & IO or low else IO)
            low = self.card.step(lines, bool(oe & IO))
            self.dut.uio_in.value = lines
            self.samples.append(lines)

    async def do(self, words, count):
        """Start an operation and read count reply words."""
        await self.spi.write(host.engine_addr(1, host.TX_FIFO), words)
        got = []
        while len(got) < count:
            level = ((await self.spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2) & 3
            if level:
                got += await self.spi.read(host.engine_addr(1, host.RX_FIFO), level)
        return got

    async def command(self, ctrl, addr=0, data=0, read=0, leave=False):
        words = [read, ctrl | addr << 8 | data << 16 | (BREAK_CMD if leave else 0)]
        return await self.do(words, read or 1)

    async def settle(self, us=60):
        await ClockCycles(self.dut.clk, round(us * US / self.speed))

    def sigrok(self, samples=None):
        """(row, first text) of sigrok's operations and breaks."""
        out = oracle.decode(SIGROK_ID, samples or self.samples,
                            CLOCK_HZ / self.step / self.speed,
                            {'clk': 0, 'io': 1, 'rst': 2}, annotations=True)
        return [(d[0], d[1][0]) for _, _, d in out
                if d[0] in (ATR_ROW, CMD_ROW, OUT_ROW, PROC_ROW, INTR_ROW)]


def hexes(data):
    return ' '.join('%02x' % b for b in data)


@cocotb.test(skip=oracle is None)
async def chip_sle44xx_real_rate(dut):
    """Answer-to-reset at 50 kHz, and one cut short by a break."""
    bench = Bench(dut, await reset(dut), 1)
    await bench.start()
    head = bench.card.main[:4]
    assert await bench.do([RESET | 4], 4) == head
    assert await bench.do([RESET | BREAK_ATR | 1], 1) == head[:1]
    await bench.settle()
    rows = bench.sigrok()
    assert rows[0] == (ATR_ROW, 'Answer To Reset: ' + hexes(head)), rows
    assert rows[1:] == [(ATR_ROW, 'Answer To Reset: ' + hexes(head[:1])),
                        (INTR_ROW, 'Interrupt')], rows
    # CLK periods inside a byte are 20 us.
    rises = [k for k in range(1, len(bench.samples))
             if bench.samples[k] & ~bench.samples[k - 1] & CLK]
    assert abs((rises[8] - rises[1]) * bench.step / US / 7 - 20) < 0.1


@cocotb.test(skip=oracle is None)
async def chip_sle44xx_session(dut):
    """The data sheet's PSC verification, a write, and reads up to the end of
    the memory, from the middle (left by a break), and of the other two
    memories. The commands follow each other without a pause from the host."""
    bench = Bench(dut, await reset(dut), 8)
    card = bench.card
    await bench.start()
    want = []

    async def read(ctrl, addr, count, data, text, leave=False):
        assert await bench.command(ctrl, addr, read=count, leave=leave) == data
        want.extend([(CMD_ROW, text), (OUT_ROW, 'Outgoing: ' + hexes(data))])
        if leave:
            want.append((INTR_ROW, 'Interrupt'))

    async def write(ctrl, addr, data, text, clocks):
        assert await bench.command(ctrl, addr, data) == [clocks]
        want.extend([(CMD_ROW, text + ', addr %02x, data %02x' % (addr, data)),
                     (PROC_ROW, None)])

    assert await bench.do([RESET | 4], 4) == card.main[:4]
    want.append((ATR_ROW, 'Answer To Reset: ' + hexes(card.main[:4])))
    await read(READ_SEC, 0, 4, [7, 0, 0, 0], 'read security memory')
    busy = card.busy - 1            # the stop pulse is the first clock
    await write(UPDATE, 0x81, 0x5A, 'update main memory', 2)     # locked: refused
    await write(UPDATE_SEC, 0, 3, 'update security memory', busy)
    for k, byte in enumerate(card.psc):
        await write(COMPARE, k + 1, byte, 'compare verification data', busy)
    await write(UPDATE_SEC, 0, 0xFF, 'update security memory', busy)
    await read(READ_SEC, 0, 4, [7] + card.psc, 'read security memory')
    await write(UPDATE, 0x81, 0x5A, 'update main memory', busy)
    assert card.main[0x81] == 0x5A
    await read(READ, 0x80, 3, card.main[0x80:0x83], 'read main memory, addr 80', leave=True)
    await read(READ, 0xFD, 3, card.main[0xFD:], 'read main memory, addr fd')
    await read(READ_PROT, 0, 4, [0xFF, 0xFF, 0xF0, 0x0F], 'read protection memory, addr 00')
    await bench.settle()
    rows = bench.sigrok()
    assert len(rows) == len(want), rows
    for got, exp in zip(rows, want):
        assert got[0] == exp[0] and exp[1] in (None, got[1]), (got, exp)
        if got[0] == PROC_ROW:
            assert got[1].endswith('I/O 1'), got


@cocotb.test(skip=oracle is None)
async def chip_sle44xx_negative(dut):
    """A wrong security code is refused by the card and the reader reports the
    short processing time; a write that never ends is not taken for one that
    did; flipped I/O bits change what sigrok reads."""
    bench = Bench(dut, await reset(dut), 8)
    card = bench.card
    await bench.start()
    assert await bench.do([RESET | 4], 4) == card.main[:4]
    assert await bench.command(UPDATE_SEC, 0, 3) == [card.busy - 1]
    assert (await bench.command(COMPARE, 1, card.psc[0] ^ 1))[0] < 8
    assert (await bench.command(UPDATE, 0x40, 1))[0] < 8
    assert not card.open
    await bench.settle()
    good = bench.sigrok()
    text = 'Answer To Reset: ' + hexes(card.main[:4])
    assert good[0] == (ATR_ROW, text)
    # Flip I/O around one CLK pulse: bit 9 of the answer, bit 0 of an address.
    s = bench.samples
    rises = [k for k in range(1, len(s)) if s[k] & ~s[k - 1] & CLK]
    falls = [k for k in range(1, len(s)) if ~s[k] & s[k - 1] & CLK]

    def flip(pulse):
        a, b = rises[pulse] - 4, falls[pulse] + 4
        return bench.sigrok(s[:a] + [v ^ IO for v in s[a:b]] + s[b:])
    changed = list(card.main[:4])
    changed[1] ^= 2
    assert flip(1 + 9)[0] == (ATR_ROW, 'Answer To Reset: ' + hexes(changed))
    assert good[1][1] == 'update security memory, addr 00, data 03'
    assert flip(33 + 1 + 8)[1][1] == 'update security memory, addr 01, data 03'
    # The card stays busy: no reply while it holds I/O low.
    card.busy = 10_000
    await bench.spi.write(host.engine_addr(1, host.TX_FIFO), [0, UPDATE_SEC | 1 << 16])
    await bench.settle(1500)
    assert (await bench.spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2 & 3 == 0
