"""DALI control device and control gear through the Tiny Tapeout pins (sealed
list #32).

The bus partners follow general knowledge of IEC 62386-101 and -102, which
were not opened when this was written: Manchester bits of
two half bits Te = 416.7 us, a start bit, 16 or 8 data bits MSB first and
4 Te of stop time; an answer comes 7 to 22 Te after the stop time, and the
next forward frame at least 22 Te after it. Frames take 14 ms at the real
rate, so the tests divide the clock divider by SPEED and give sigrok a sample
rate that is lower by the same factor."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'dali'
SPEED = 64                        # times the nominal rate
DIV = round(0x186A0 / SPEED)
STEP = 8                          # clocks per bus sample
TE = 416.667e-6 * 60e6 / SPEED / STEP     # samples in half a bit
CTRL, GEAR = 0, 2                 # engines; TX on uo_out[0] and uo_out[1]
ASK = 1 << 15
NONE, INVALID, SENT = 0x100, 0x200, 0x300


def halves(bits):
    """Line levels of the half bits of a frame, start bit first."""
    return [x for b in [1] + list(bits) for x in (1 - b, b)]


def msb(value, n):
    return [(value >> (n - 1 - i)) & 1 for i in range(n)]


class Partner:
    """The other end of the bus. It turns the line into frames by measuring
    the time between edges, and sends the half bits that `send` queues. `te`
    is its own half bit in samples."""

    def __init__(self, te=TE):
        self.te, self.now, self.level = te, 0, 1
        self.edges = []                     # (time, new level) of this frame
        self.frames = []                    # (bits or None, start, end of stop)
        self.queue, self.out = [], 1        # (time, level)
        self.reply = {}                     # frame value: half bits to answer
        self.delay = 12

    def send(self, levels, after):
        """Queue half bits `after` half bits from now."""
        t = self.now + after * self.te
        for k, v in enumerate(levels):
            self.queue.append((t + k * self.te, v))
        self.queue.append((t + len(levels) * self.te, 1))

    def step(self, line):
        self.now += 1
        if line != self.level:
            self.edges.append((self.now, line))
            self.level = line
        elif self.edges and line and self.now - self.edges[-1][0] > 5 * TE:
            self.finish()
        while self.queue and self.now >= self.queue[0][0]:
            self.out = self.queue.pop(0)[1]
        return self.out

    def finish(self):
        edges, self.edges = self.edges, []
        levels = []
        for (a, v), (b, _) in zip(edges, edges[1:]):
            n = (b - a) / TE
            if not (0.8 < n < 1.25 or 1.7 < n < 2.3):
                levels = [1, 1]
                break
            levels += [v] * round(n)
        if len(levels) % 2:                 # the second half of a final 1
            levels.append(1)
        pairs = list(zip(levels[::2], levels[1::2]))
        bits = [b for _, b in pairs]
        good = all(a != b for a, b in pairs) and bits and bits[0] == 1
        end = edges[-1][0] + (TE if bits and bits[-1] else 0)
        self.frames.append((bits[1:] if good else None, edges[0][0], end + 4 * TE))
        if good and len(bits) == 17:
            value = int(''.join(map(str, bits[1:])), 2)
            if value in self.reply:
                self.send(self.reply[value], self.delay - (self.now - end) / self.te + 4)


class Bus:
    def __init__(self, dut, spi, partners):
        self.dut, self.spi, self.partners, self.line = dut, spi, partners, []
        self.sent = {0: [], 1: []}          # the chip's own TX pins
        spi._pin(0, 1)

    async def run(self):
        while True:
            await ClockCycles(self.dut.clk, STEP, rising=False)
            uo = int(self.dut.uo_out.value)
            level = uo & uo >> 1 & 1
            for p in self.partners:
                level &= p.out
            for p in self.partners:
                p.step(level)
            self.spi._pin(0, level)
            self.line.append(level)
            for k in self.sent:
                self.sent[k].append(uo >> k & 1)


async def start(dut, partners, engines=(CTRL, GEAR)):
    spi = await reset(dut)
    base = 0
    for e, name, pin in ((CTRL, 'controller', 0), (GEAR, 'gear', 1)):
        if e not in engines:
            await spi.write(host.xbar_out_addr(pin), [host.route(host.SRC_CONST1)])
            continue
        prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'dali', f'dali_{name}.cham'),
                                 base)[0]
        base += len(prog.words)
        await spi.write(prog.base, prog.words)
        await spi.write(host.xbar_out_addr(pin), [host.route(host.src_engine(e, 0))])
        await spi.write(host.engine_addr(e, host.CFG0),
                        host.cfg_words(prog.config(), DIV, out_right=False, in_right=False))
    bus = Bus(dut, spi, partners)
    for e in engines:                       # TX goes high before the bus looks
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
    task = cocotb.start_soon(bus.run())
    return spi, bus, task


async def level(spi, engine):
    """(TX level, RX level) of an engine's FIFOs."""
    s = (await spi.read(host.engine_addr(engine, host.FIFO_STATUS)))[0]
    return s & 3, s >> 2 & 3


async def forward(spi, words):
    """Queue forward frames back to back; returns the reply to each."""
    todo, got = list(words), []
    while len(got) < len(words):
        room, ready = await level(spi, CTRL)
        if ready:
            got += await spi.read(host.engine_addr(CTRL, host.RX_FIFO), ready)
        if room < 2 and todo:
            await spi.write(host.engine_addr(CTRL, host.TX_FIFO), todo[:2 - room])
            todo = todo[2 - room:]
        await ClockCycles(spi.dut.clk, 200)
    return got


def check_timing(tx):
    """Every level the chip drives inside a frame lasts Te or 2 Te."""
    edges = [k for k in range(1, len(tx)) if tx[k] != tx[k - 1]]
    assert edges
    for a, b in zip(edges, edges[1:]):
        n = (b - a) / TE
        assert abs(n - 1) < 0.04 or abs(n - 2) < 0.04 or (n > 11 and tx[a]), n


def decoded(line):
    """sigrok's raw data and reply values and its command texts, in order."""
    ann = oracle.decode(SIGROK_ID, line, CLOCK_HZ / STEP / SPEED, {'dali': 0}, annotations=True)
    raw = [t[0] for _, _, (a, t) in ann if a == 7 and t[0][0] == 'R']
    return raw, [t[0] for _, _, (a, t) in ann if a in (4, 5)]


def raw_texts(frames):
    out = []
    for f in frames:
        out += ['Reply: %02X' % f[1]] if isinstance(f, tuple) else \
            ['Raw data: %02X' % (f >> 8), 'Raw data: %02X' % (f & 0xFF)]
    return out


@cocotb.test(skip=oracle is None)
async def chip_dali_controller(dut):
    """Forward frames to a gear model, queued back to back: answers with the
    model's clock 8 % fast and at both ends of the answer window, no answer, and
    frames that ask for none."""
    rng = random.Random(32)
    gear = Partner(TE / 1.08)
    answer = rng.randrange(256)
    # 0x03A0: query the level of short address 1. 0xFF90: broadcast query status.
    gear.reply = {0x03A0: halves(msb(answer, 8)), 0xFF90: halves(msb(0xFF, 8))}
    gear.delay = 7.5
    spi, bus, task = await start(dut, [gear], (CTRL,))
    level_frame = rng.randrange(64) << 9 | rng.randrange(256)       # arc power
    got = await forward(spi, [0x03A0 << 16 | ASK, level_frame << 16, 0x0590 << 16 | ASK])
    assert got == [answer, SENT, NONE], [hex(g) for g in got]
    gear.delay = 23                            # 21.3 Te of the chip's
    assert await forward(spi, [0xFF90 << 16 | ASK]) == [0xFF]
    await ClockCycles(dut.clk, round(8 * TE) * STEP)
    task.cancel()
    order = [0x03A0, (8, answer), level_frame, 0x0590, 0xFF90, (8, 0xFF)]
    want = [msb(f[1], 8) if isinstance(f, tuple) else msb(f, 16) for f in order]
    assert [f[0] for f in gear.frames] == want
    for (_, _, end), (bits, begin, _) in zip(gear.frames, gear.frames[1:]):
        if len(bits) == 16:
            assert (begin - end) / TE >= 22, (begin - end) / TE
    check_timing(bus.sent[0])
    raw, texts = decoded(bus.line)
    assert raw == raw_texts(order), raw
    assert 'Short address: 1' in texts and 'Command: 160 (Query Level)' in texts, texts
    assert 'Arc Power Level: %d' % (level_frame & 0xFF) in texts


@cocotb.test(skip=oracle is None)
async def chip_dali_gear(dut):
    """Forward frames from a controller model with its clock 8 % slow and 8 % fast.
    The gear answers one, stays silent for one, drops a late answer, and
    ignores a frame of 17 bits, a short one and a broken one."""
    rng = random.Random(62386)
    ctrl = Partner()
    spi, bus, task = await start(dut, [ctrl], (GEAR,))
    await ClockCycles(dut.clk, round(6 * TE) * STEP)

    async def exchange(value, answer=None, speed=1.0, levels=None, late=None):
        """Send a frame; returns what the gear's host reads."""
        ctrl.te = TE / speed
        n = len(ctrl.frames)
        ctrl.send(levels or halves(msb(value, 16)), 1)
        got = []
        while len(ctrl.frames) == n or ctrl.queue:
            _, ready = await level(spi, GEAR)
            if ready:
                got += await spi.read(host.engine_addr(GEAR, host.RX_FIFO), ready)
            if got and answer is not None:
                await spi.write(host.engine_addr(GEAR, host.TX_FIFO), [answer << 24])
                answer = None
        if not got:
            _, ready = await level(spi, GEAR)
            got = await spi.read(host.engine_addr(GEAR, host.RX_FIFO), ready) if ready else []
        if answer is not None and got:
            await spi.write(host.engine_addr(GEAR, host.TX_FIFO), [answer << 24])
        await ClockCycles(dut.clk, round((24 if late is not None else 40) * TE) * STEP)
        if late is not None:
            await spi.write(host.engine_addr(GEAR, host.TX_FIFO), [late << 24])
        return got

    values = [rng.randrange(1 << 16) for _ in range(2)]
    answers = [rng.randrange(256), 0x00]
    assert await exchange(values[0], answers[0], speed=0.92) == [values[0]]
    assert await exchange(0xFFFF, late=0x77, speed=1.08) == [0xFFFF]
    assert await exchange(0x0000) == [0x0000]           # 0x77 must not go out
    bad = halves(msb(values[1], 16))
    broken = bad[:12] + [bad[12]] * 2 + bad[14:]        # bit 10 has no edge
    for levels in (bad + [1, 0], bad[:-6], broken):
        assert await exchange(None, levels=levels) == []
    assert await exchange(values[1], answers[1]) == [values[1]]
    task.cancel()

    good = [f for f in ctrl.frames if f[0] is not None and len(f[0]) in (8, 16)]
    order = [values[0], (8, answers[0]), 0xFFFF, 0x0000, values[1], (8, answers[1])]
    assert [f[0] for f in good] == [
        msb(f[1], 8) if isinstance(f, tuple) else msb(f, 16) for f in order]
    for (_, _, end), (bits, begin, _) in zip(good, good[1:]):
        if len(bits) == 8:                              # 7 to 22 Te after the stop
            assert 7 <= (begin - end) / TE <= 22, (begin - end) / TE
    check_timing(bus.sent[1])
    raw, _ = decoded(bus.line)
    # sigrok has no error for a missing middle edge: it reads the broken frame
    # with bit 10 inverted. The chip gave nothing for it (above).
    assert raw == raw_texts(order[:4] + [values[1] ^ 0x400] + order[4:]), raw


@cocotb.test(skip=oracle is None)
async def chip_dali_negative(dut):
    """The controller and the gear of the chip on one bus. The controller must
    flag an answer that a second gear disturbs. A bit whose halves are swapped on
    the recorded line must change what sigrok reads."""
    other = Partner()
    spi, bus, task = await start(dut, [other])

    async def ask(value, answer):
        await spi.write(host.engine_addr(CTRL, host.TX_FIFO), [value << 16 | ASK])
        while not (await level(spi, GEAR))[1]:
            pass
        assert await spi.read(host.engine_addr(GEAR, host.RX_FIFO)) == [value]
        await spi.write(host.engine_addr(GEAR, host.TX_FIFO), [answer << 24])
        while not (await level(spi, CTRL))[1]:
            pass
        return (await spi.read(host.engine_addr(CTRL, host.RX_FIFO)))[0]

    assert await ask(0x0BA0, 0x5C) == 0x5C
    mark = len(bus.line)
    other.reply = {0x0BA0: halves(msb(0xA3, 8))}
    other.delay = 14.4                          # overlaps the chip's answer
    assert await ask(0x0BA0, 0x5C) == INVALID
    task.cancel()

    line = bus.line[:mark]
    good, _ = decoded(line)
    assert good == raw_texts([0x0BA0, (8, 0x5C)])
    fall = line.index(0)
    te = round(TE)
    a = fall + round(2 * TE * 5)                # start, then bits 15 to 12, then 11
    bad = line[:a] + line[a + te:a + 2 * te] + line[a:a + te] + line[a + 2 * te:]
    changed, _ = decoded(bad)
    assert changed == raw_texts([0x03A0, (8, 0x5C)]), changed
