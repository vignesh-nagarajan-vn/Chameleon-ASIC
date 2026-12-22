"""Cross test of programs/sdcard_sd (sealed list #16), written from the
program's README and general knowledge of the SD bus, without reading the
program or its first test. The SD specification was not opened.

Rules used: both sides sample CMD at the rising edge of CLK; a token is start
0, a direction bit, 6 index bits, 32 argument bits, CRC7 and an end bit 1; a
response starts 2 to 64 clocks after the command; the next command comes at
least 8 clocks after a response, or after a command that has none; the card
gets 74 clocks or more before the first command."""

import os

import cocotb

from test import reset, ROOT
from blind_bench import Bench, bidir, in_code, out, rng
from chameleon import asm, host

CLK, CMD = out(0), bidir(0)


def crc7(bits):
    crc = 0
    for b in bits:
        crc = (crc << 1 ^ (0x09 if (crc >> 6 ^ b) & 1 else 0)) & 0x7F
    return crc


def field(value, n):
    return [value >> k & 1 for k in range(n - 1, -1, -1)]


def token(direction, index, arg, crc=None):
    body = [0, direction] + field(index, 6) + field(arg, 32)
    return body + field(crc7(body) if crc is None else crc, 7) + [1]


def number(bits):
    return int(''.join(map(str, bits)), 2)


class Card:
    """Takes tokens and plays `answers`: for each command None or (clocks to
    wait, bits). `delay` is its output delay in us after CLK falls."""

    def __init__(self, b, answers, delay=0.014):
        self.b, self.answers, self.delay = b, list(answers), delay
        self.tokens, self.clock, self.free, self.gaps = [], 0, None, []

    async def rise(self):
        await self.b.until(CLK, 0)
        await self.b.until(CLK, 1)
        self.clock += 1
        return self.b.pin(CMD)

    async def run(self):
        b = self.b
        while True:
            if await self.rise():
                continue
            self.gaps.append(self.clock - (self.free or 0) - 1)
            bits = [0] + [await self.rise() for _ in range(47)]
            self.tokens.append(bits)
            self.free = self.clock
            answer = self.answers.pop(0) if self.answers else None
            if answer is None:
                continue
            wait, reply = answer
            for _ in range(wait):
                assert await self.rise(), 'the host still drives CMD low'
            for v in reply:
                await b.until(CLK, 0)
                await b.wait(self.delay)
                b.drive(CMD, v)
                await self.rise()
            self.free = self.clock
            await b.until(CLK, 0)
            await b.wait(self.delay)
            b.drive(CMD, None)


async def start(dut, d, answers, delay=0.014):
    b = Bench(dut, await reset(dut), od=[CMD])
    spi = b.spi
    progs = {p.name: p for p in asm.assemble_file(
        os.path.join(ROOT, 'programs', 'sdcard_sd', 'sd_host.cham'))}
    for engine, name, div, cfg in ((0, 'sd_host', 0x100, dict(in_right=False)),
                                   (1, 'sd_clock', d << 8, {})):
        prog = progs[name]
        await spi.write(prog.base, prog.words)
        await spi.write(host.engine_addr(engine, host.CFG0),
                        host.cfg_words(prog.config(), div, **cfg))
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_engine(1, 0))])
    lane = host.src_lane(0)
    await spi.write(host.xbar_bidir_addr(0), [host.route(lane, lane)])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane0_p=in_code(CMD))])
    for off, word in [(host.L_DIV, 8 * d << 8), (host.L_CTRL, host.lane_ctrl(7)),
                      (host.L_SYNC, host.lane_sync(0b10, 2))] + \
            host.lane_crc_preset('a', 7, 0x09, 0, 0, 0x09):
        await spi.write(host.lane_addr(0, off), [word])
    card = Card(b, answers, delay)
    await b.start(1, 0)
    cocotb.start_soon(card.run())
    return b, card


def command(index, arg, kind):
    return [arg, (0x40 | index) << 24 | kind]


async def run(b, commands, replies):
    task = cocotb.start_soon(b.get(0, replies))
    await b.put(0, [w for c in commands for w in command(*c)])
    return await task


def check(card, commands, gap=8):
    assert card.tokens == [token(1, i, a) for i, a, _ in commands]
    assert card.gaps[0] >= 74, card.gaps
    assert all(g >= gap for g in card.gaps[1:]), card.gaps


@cocotb.test()
async def cross_sd_response_window(dut):
    """Queued commands with extreme arguments. The card answers at both ends of
    the 2 to 64 clock window, short and long, at 7.5 MHz."""
    r = rng('sd window')
    cid = [r.randrange(1 << 32) for _ in range(4)]
    long = [0, 0] + [1] * 6 + [b for w in cid for b in field(w, 32)]
    args = [0, 0xFFFFFFFF, r.randrange(1 << 32), 0]
    todo = [(17, args[0], 1), (63, args[1], 1), (2, args[3], 2), (0, args[2], 1)]
    answers = [(2, token(0, 17, 0)), (63, token(0, 63, 0xFFFFFFFF)), (63, long),
               (3, token(0, 0, 0x5555AAAA))]
    b, card = await start(dut, 1, answers)
    got = await run(b, todo, 2 + 2 + 5 + 2)
    assert got[0] == 0 and got[2] == 0xFFFFFFFF and got[4:8] == cid, [hex(w) for w in got]
    assert got[9] == 0x5555AAAA
    for word, index in ((got[1], 17), (got[3], 63), (got[10], 0)):
        assert word & 7 == 1 and word >> 9 & 63 == index and not word >> 15 & 1, hex(word)
    assert got[8] >> 1 & 3 == 0 and got[8] >> 9 & 63 == 63, hex(got[8])
    check(card, todo)


@cocotb.test()
async def cross_sd_after_silence(dut):
    """A silent card, then commands without a response, then a good answer: the
    status words and the 8 clocks before every command."""
    todo = [(13, 0x12345678, 1), (0, 0, 0), (0, 0, 0), (8, 0x1AA, 1), (2, 0, 2), (3, 0, 1)]
    answers = [None, None, None, (5, token(0, 8, 0x1AA)), None, (2, token(0, 3, 0xB3680500))]
    b, card = await start(dut, 1, answers)
    got = await run(b, todo, 1 + 1 + 1 + 2 + 1 + 2)
    assert got[0] & 7 == 2 and got[1] & 7 == 4 and got[2] & 7 == 4, [hex(w) for w in got]
    assert got[3] == 0x1AA and got[4] & 7 == 1
    assert got[5] & 7 == 2
    assert got[6] == 0xB3680500 and got[7] & 7 == 1
    check(card, todo)


@cocotb.test()
async def cross_sd_cut_and_echo(dut):
    """A response that stops in the middle (the card lets go of CMD) is an
    error, and the next command works. A token with the direction bit of a
    host shows in bit 15. At 2.5 MHz with 150 ns of output delay."""
    r = rng('sd cut')
    a, c, e = (r.randrange(1 << 32) for _ in range(3))
    todo = [(7, 1, 1), (7, 2, 1), (9, 3, 1), (55, 4, 1)]
    answers = [(4, token(0, 7, a)[:20]), (4, token(0, 7, a)), (4, token(1, 9, c)),
               (9, token(0, 55, e))]
    b, card = await start(dut, 3, answers, delay=0.150)
    got = await run(b, todo, 8)
    assert not got[1] & 1, hex(got[1])
    assert got[2] == a and got[3] & 7 == 1 and not got[3] >> 15 & 1
    assert got[4] == c and got[5] >> 15 & 1
    assert got[6] == e and got[7] & 7 == 1
    check(card, todo)
