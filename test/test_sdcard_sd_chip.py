"""SD card host on the CMD line through the Tiny Tapeout pins (sealed list
#16).

The card model follows general knowledge of the SD Physical Layer Simplified
Specification (identification, CRC7, responses, NCR, NRC and NCC), which was
not opened when this was written. It shares no code with the program: it computes its own
CRC7 and ignores a command whose CRC is wrong. sigrok's sdcard_sd decoder
reads the same lines."""

import os
import random

import cocotb
from cocotb.triggers import FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'sdcard_sd'
PROGRAM = os.path.join(ROOT, 'programs', 'sdcard_sd', 'sd_host.cham')
CMD_ENGINE, CLK_ENGINE = 0, 1     # CLK one slot after CMD: see the README
IDENT, FAST = 19, 1               # DIV of the clock engine: 395 kHz, 7.5 MHz
NONE, SHORT, LONG = 0, 1, 2
CRC_OK, TIMEOUT, NOT_EXPECTED = 1, 2, 4


def crc7(bits):
    """x^7 + x^3 + 1, initial value 0, over bits in line order."""
    reg = 0
    for b in bits:
        reg = (reg << 1) | b
        if reg & 0x80:
            reg ^= 0x89
    for _ in range(7):
        reg <<= 1
        if reg & 0x80:
            reg ^= 0x89
    return reg


def msb(value, n):
    return [(value >> (n - 1 - i)) & 1 for i in range(n)]


def number(bits):
    return int(''.join(map(str, bits)), 2)


def token(first, arg):
    bits = msb(first, 8) + msb(arg, 32)
    return bits + msb(crc7(bits), 7) + [1]


class Card:
    """An SD card's CMD line. `rise(cmd)` runs at each rising SCLK edge and
    `fall()` at each falling one; `drive` is the level it drives, or None.
    `ncr` gives the clocks between a command's end bit and the response."""

    RCA = 0xB368

    def __init__(self, ncr, seed=0):
        rng = random.Random(seed)
        self.ncr = ncr
        self.cid = rng.getrandbits(120)
        self.csd = rng.getrandbits(120)
        self.state, self.app, self.crc_error = 'idle', False, False
        self.drive, self.out, self.token = None, [], None
        self.clocks, self.seen = 0, []        # seen: (index, arg, start clock)
        self.log, self.gaps, self.busy_until = [], [], 0
        self.corrupt = None                   # response bit to flip
        self.tries = 0

    def fall(self):
        if self.out and self.wait == 0:
            self.drive = self.out.pop(0)
            if not self.out:
                self.busy_until = self.clocks + 1  # the end bit's rising edge
        else:
            self.drive = None
            if self.out:
                self.wait -= 1

    def rise(self, cmd):
        self.clocks += 1
        if self.drive is not None or self.out:
            return
        if self.token is None:
            if cmd == 0:
                self.gaps.append(self.clocks - self.busy_until - 1)
                self.token = [0]
            return
        self.token.append(cmd)
        if len(self.token) == 48:
            bits, self.token = self.token, None
            self.busy_until = self.clocks
            self.command(bits)

    def status(self):
        n = ['idle', 'ready', 'ident', 'stby', 'tran'].index(self.state)
        s = self.crc_error << 23 | n << 9 | 1 << 8 | self.app << 5
        self.crc_error = False
        return s

    def respond(self, bits):
        if self.corrupt is not None:
            bits[self.corrupt] ^= 1
            self.corrupt = None
        self.out, self.wait = bits, self.ncr()

    def command(self, bits):
        index, arg = number(bits[2:8]), number(bits[8:40])
        good = bits[1] == 1 and bits[47] == 1 and number(bits[40:47]) == crc7(bits[:40])
        self.log.append((index, arg, good))
        if not good:
            self.crc_error = True
            return
        app, self.app = self.app, False
        if index == 0:
            self.state = 'idle'
        elif index == 8:
            self.respond(token(8, arg & 0xFFF))
        elif index == 55:
            self.app = True
            self.respond(token(55, self.status()))
        elif index == 41 and app:
            self.tries += 1
            ready = self.tries > 1
            if ready:
                self.state = 'ready'
            self.respond([0, 0] + [1] * 6 + msb(ready << 31 | 1 << 30 | 0xFF8000, 32) + [1] * 8)
        elif index in (2, 9, 10):
            reg = self.csd if index == 9 else self.cid
            data = msb(reg, 120)
            self.respond([0, 0] + [1] * 6 + data + msb(crc7(data), 7) + [1])
            if index == 2:
                self.state = 'ident'
        elif index == 3:
            self.respond(token(3, self.RCA << 16 | self.status() & 0x1FFF))
            self.state = 'stby'              # the status shows the state before
        elif index in (7, 13) and arg >> 16 != self.RCA:
            pass                               # another card is addressed
        else:
            s = self.status()
            if index == 7:
                self.state = 'tran'
            self.respond(token(index, s))


class Bench:
    def __init__(self, dut, card):
        self.dut, self.card, self.samples = dut, card, []
        dut.uio_in.value = 0xFF

    async def run(self):
        """The CMD line with a pull-up, one step per clock. The card's output
        changes one clock (17 ns) after the falling SCLK edge it sees."""
        clk, level = 0, 1
        while True:
            await FallingEdge(self.dut.clk)
            now = int(self.dut.uo_out.value) & 1
            out, oe = int(self.dut.uio_out.value) & 1, int(self.dut.uio_oe.value) & 1
            assert not (oe and self.card.drive is not None), 'both sides drive CMD'
            if now and not clk:
                self.card.rise(level)          # the level before this edge
            level = out if oe else 1 if self.card.drive is None else self.card.drive
            self.dut.uio_in.value = 0xFE | level
            self.samples.append(now | level << 1 | oe << 2)
            if clk and not now:
                self.card.fall()
            clk = now


async def set_rate(spi, progs, div):
    """Stop both engines, set SCLK to 7.5 MHz / div and start again."""
    clock, cmd = progs
    for e in (CMD_ENGINE, CLK_ENGINE):
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_STOP])
    await spi.write(host.lane_addr(0, host.L_DIV), [8 * div << 8])
    await spi.write(host.engine_addr(CLK_ENGINE, host.CFG0), host.cfg_words(clock.config(), div << 8))
    await spi.write(host.engine_addr(CMD_ENGINE, host.CFG0),
                    host.cfg_words(cmd.config(), 0x100, in_right=False))
    for e in (CLK_ENGINE, CMD_ENGINE):
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])


async def start(dut, card, div):
    spi = await reset(dut)
    bench = Bench(dut, card)
    progs = asm.assemble_file(PROGRAM)
    assert [p.name for p in progs] == ['sd_clock', 'sd_host']
    for p in progs:
        await spi.write(p.base, p.words)
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_engine(CLK_ENGINE, 0))])
    lane = host.src_lane(0)
    await spi.write(host.xbar_bidir_addr(0), [host.route(lane, oe_src=lane)])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane0_p=host.in_pin_uio(0))])
    regs = [(host.L_CTRL, host.lane_ctrl(7)), (host.L_SYNC, host.lane_sync(0b10, 2))]
    regs += host.lane_crc_preset('a', 7, 0x09, 0, 0, residue=0x09)   # after the end bit
    for off, word in regs:
        await spi.write(host.lane_addr(0, off), [word])
    task = cocotb.start_soon(bench.run())
    await set_rate(spi, progs, div)
    return spi, bench, progs, task


async def commands(spi, items):
    """Queue (index, argument, kind) commands back to back; returns a list
    of (response words, status)."""
    words = [w for i, a, k in items for w in (a, (0x40 | i) << 24 | k)]
    sizes = [{NONE: 1, SHORT: 2, LONG: 5}[k] for _, _, k in items]
    got = []
    while len(got) < sum(sizes):
        status = (await spi.read(host.engine_addr(CMD_ENGINE, host.FIFO_STATUS)))[0]
        room, ready = 2 - (status & 3), (status >> 2) & 3
        if ready:
            got += await spi.read(host.engine_addr(CMD_ENGINE, host.RX_FIFO), ready)
            if got[-1] & 0xFFFF_FFF8 == 0 and got[-1] & TIMEOUT:
                return got              # a timeout gives the status alone
        if room and words:
            await spi.write(host.engine_addr(CMD_ENGINE, host.TX_FIFO), words[:room])
            words = words[room:]
    out = []
    for n in sizes:
        out.append((got[:n - 1], got[n - 1]))
        got = got[n:]
    return out


def reply(index):
    return index << 9 | CRC_OK


def decoded(samples):
    """What sigrok saw: (name, bits of the token as a number) per token, plus
    the argument and CRC texts."""
    ann = oracle.decode(SIGROK_ID, [s & 3 for s in samples], CLOCK_HZ, {'clk': 0, 'cmd': 1},
                        annotations=True)
    raw = {}
    for ss, _, (_, texts) in ann:
        if texts in (['0'], ['1']):
            raw[ss] = texts[0]
    tokens = []
    for ss, es, (_, texts) in ann:
        t = texts[0]
        if t.startswith('Response: ') or (t.split(' ')[0].rstrip('0123456789') in ('CMD', 'ACMD')
                                          and len(texts) == 3 and es - ss > 47 * 8):
            bits = [raw[k] for k in sorted(raw) if ss <= k < es]
            tokens.append((t.split(':')[1].strip() if t[0] == 'R' else t.split(' ')[0], number(bits)))
    texts = [t[0] for _, _, (_, t) in ann]
    return tokens, texts


def check_line(bench, div, begin, end=None):
    """SCLK period and CMD setup and hold at the card, from the samples."""
    s = bench.samples[begin:end]
    rises = [k for k in range(1, len(s)) if s[k] & 1 and not s[k - 1] & 1]
    assert {b - a for a, b in zip(rises, rises[1:])} == {8 * div}
    moves = [k for k in range(1, len(s)) if s[k] & 4 and s[k - 1] & 4 and (s[k] ^ s[k - 1]) & 2]
    assert moves
    edges = set(rises)
    for k in moves:                     # 5 ns setup and hold: one clock is 17 ns
        assert not {k - 1, k, k + 1} & edges, 'CMD moves at a rising edge'


@cocotb.test(skip=oracle is None)
async def chip_sd_identification(dut):
    """The start-up of a card at 395 kHz: CMD0, CMD8, ACMD41 until the card is
    ready, CMD2, CMD3; responses come after 2 to 5 clocks."""
    rng = random.Random(16)
    card = Card(lambda: rng.randint(2, 5), seed=1)
    spi, bench, _, task = await start(dut, card, IDENT)
    got = await commands(spi, [
        (0, 0, NONE), (8, 0x1AA, SHORT), (55, 0, SHORT), (41, 0x40FF8000, SHORT)])
    assert got[0] == ([], NOT_EXPECTED)
    assert got[1] == ([0x1AA], reply(8))
    assert got[2] == ([0x120], reply(55))
    ocr, status = got[3]
    assert ocr == [0x40FF8000] and status == 63 << 9          # R3 has no CRC
    await FallingEdge(dut.clk)
    got = await commands(spi, [
        (55, 0, SHORT), (41, 0x40FF8000, SHORT), (2, 0, LONG), (3, 0, SHORT)])
    assert got[1][0] == [0xC0FF8000]
    cid = number([b for w in got[2][0] for b in msb(w, 32)])
    assert cid >> 8 == card.cid and got[2][1] == reply(63)
    assert got[3] == ([card.RCA << 16 | 0x500], reply(3))
    task.cancel()
    assert [g for *_, g in card.log] == [True] * 8
    first = next(k for k, s in enumerate(bench.samples) if s & 4)
    edges = sum(1 for a, b in zip(bench.samples[:first], bench.samples[1:first]) if b & ~a & 1)
    assert edges >= 74, edges
    assert min(card.gaps[1:]) >= 8, card.gaps
    begin = next(k for k, s in enumerate(bench.samples) if s & 1)
    check_line(bench, IDENT, begin)

    tokens, texts = decoded(bench.samples)
    assert [n for n, _ in tokens] == [
        'CMD0', 'CMD8', 'R7', 'CMD55', 'R1', 'ACMD41', 'R3', 'CMD55', 'R1', 'ACMD41', 'R3',
        'CMD2', 'R2', 'CMD3', 'R6'], tokens
    values = [v for _, v in tokens]
    assert values[0] == 0x400000000095                        # the known CMD0 frame
    assert values[1] == 0x48000001AA87                        # and the known CMD8 frame
    assert values[2] == number(token(8, 0x1AA))
    assert values[5] == number(token(0x69, 0x40FF8000))
    assert values[12] & (1 << 128) - 1 == cid
    assert 'Argument: 0x000001aa' in texts and 'Transmission: card' in texts


@cocotb.test(skip=oracle is None)
async def chip_sd_transfer_clock(dut):
    """7.5 MHz: random arguments, short and long responses at any NCR from 2
    to 64 clocks, and commands queued back to back."""
    rng = random.Random(7)
    waits = [2, 64, 3, 17, 2, 33, 2, 5, 9]
    card = Card(lambda: waits.pop(0) if waits else 2, seed=2)
    card.state = 'stby'
    spi, bench, _, task = await start(dut, card, FAST)
    rca = card.RCA << 16
    args = [rng.getrandbits(32) for _ in range(4)]
    items = [(9, rca, LONG), (13, rca, SHORT), (7, rca, SHORT), (16, args[0], SHORT),
             (10, rca, LONG), (17, args[1], SHORT), (24, args[2], SHORT), (18, args[3], SHORT)]
    got = await commands(spi, items)
    task.cancel()
    csd = number([b for w in got[0][0] for b in msb(w, 32)])
    cid = number([b for w in got[4][0] for b in msb(w, 32)])
    assert csd >> 8 == card.csd and cid >> 8 == card.cid
    assert [s for _, s in got] == [reply(63 if k == LONG else i) for i, _, k in items], got
    assert got[1][0] == [0x700] and got[2][0] == [0x700] and got[3][0] == [0x900]
    assert card.log == [(i, a, True) for i, a, _ in items]
    assert min(card.gaps[1:]) >= 8, card.gaps
    check_line(bench, FAST, next(k for k, s in enumerate(bench.samples) if s & 1))
    tokens, _ = decoded(bench.samples)
    want = []
    for (i, a, k), (words, _) in zip(items, got):
        want.append(('CMD%d' % i, number(token(0x40 | i, a))))
        resp = number([0, 0] + [1] * 6 + [b for w in words for b in msb(w, 32)]) if k == LONG \
            else number(token(i, words[0]))
        want.append(('R2' if k == LONG else 'R6' if i == 7 else 'R1', resp))
    assert tokens == want, tokens


@cocotb.test(skip=oracle is None)
async def chip_sd_negative(dut):
    """A flipped bit in a response must clear the CRC flag, a silent card must
    time out, and the next command must then work. A flipped bit on the
    recorded line must change what sigrok reads and break its CRC7."""
    card = Card(lambda: 2, seed=3)
    card.state = 'stby'
    spi, bench, _, task = await start(dut, card, FAST)
    rca = card.RCA << 16
    for kind, index, bit in ((SHORT, 13, 20), (SHORT, 13, 44), (SHORT, 13, 47),
                             (LONG, 9, 60), (LONG, 9, 135)):
        card.corrupt = bit
        (_, status), = await commands(spi, [(index, rca, kind)])
        assert status == (63 if kind == LONG else index) << 9, (bit, bin(status))
        (_, status), = await commands(spi, [(13, rca, SHORT)])
        assert status == reply(13), bin(status)
    mark = len(bench.samples)
    assert await commands(spi, [(13, 0x1234 << 16, SHORT)]) == [TIMEOUT]
    (_, status), = await commands(spi, [(13, rca, SHORT)])
    assert status == reply(13)
    task.cancel()
    assert min(card.gaps[1:]) >= 8

    line = bench.samples[:mark]
    good = decoded(line)[0]
    first = next(k for k, s in enumerate(line) if s & 4)
    flip = first + 8 * 20                      # bit 20 of the first command
    bad = list(line)
    bad[flip:flip + 8] = [s ^ 2 for s in bad[flip:flip + 8]]
    seen = decoded(bad)[0]
    assert good[0][1] ^ seen[0][1] == 1 << 27
    for value, right in ((good[0][1], True), (seen[0][1], False)):
        bits = msb(value, 48)
        assert (crc7(bits[:40]) == number(bits[40:47])) == right
