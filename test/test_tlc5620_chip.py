"""TLC5620 quad DAC interface through the chip pins: controller and DAC side
(sealed list #9). Timing limits are those of the TI TLC5620C datasheet,
"recommended operating conditions"."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'tlc5620'
CLK, DATA, LOAD, LDAC = 1, 2, 4, 8
CHANNELS = {'clk': 0, 'data': 1, 'load': 2, 'ldac': 3}
NS = 1e9 / CLOCK_HZ
UPDATE = 0xFFFFF2FB


def program(name):
    return asm.assemble_file(os.path.join(ROOT, 'programs', 'tlc5620', name + '.cham'))[0]


def word(cmd, ldac=0, update=0):
    return ldac << 15 | cmd << 4 | update << 3


def command(dac, rng, value):
    return dac << 9 | rng << 8 | value


async def start_controller(dut, div=0x3C0):  # 3.75: a 250 ns tick, CLK 1 MHz
    spi = await reset(dut)
    prog = program('tlc5620_controller')
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), div, out_right=False,
                                   pull_bits=16, out_base=1))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 60)
    return spi


async def send(dut, spi, words):
    """Queue the words, two to a write so that frames run back to back, and
    return one sample per clock of the four pins."""
    samples = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            samples.append(int(dut.uo_out.value) & 15)

    recorder = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 60)
    for k in range(0, len(words), 2):
        while (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3:
            pass
        await spi.write(host.engine_addr(0, host.TX_FIFO), words[k:k + 2])
    while (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3:
        pass
    await ClockCycles(dut.clk, 900)
    recorder.cancel()
    assert (await spi.read(host.global_addr(host.G_HOST_STATUS)))[0] == 0
    return samples


def edges(samples, pin, level):
    return [k for k in range(1, len(samples))
            if bool(samples[k] & pin) == bool(level)
            and bool(samples[k - 1] & pin) != bool(level)]


def check_timing(samples):
    """The datasheet's limits, on every edge of the recording."""
    eps = 1  # ns, rounding of the 16.666 ns clock
    clk_f, load_f, load_r = (edges(samples, CLK, 0), edges(samples, LOAD, 0),
                             edges(samples, LOAD, 1))
    ldac_f, ldac_r = edges(samples, LDAC, 0), edges(samples, LDAC, 1)
    data = edges(samples, DATA, 0) + edges(samples, DATA, 1)
    for f in clk_f:
        assert all(abs(d - f) * NS >= 50 for d in data), 'DATA setup or valid time'
        assert not any(0 <= (n - f) * NS < 50 - eps for n in load_f), 'CLK to LOAD'
        assert not any(0 <= (f - r) * NS < 50 - eps for r in load_r), 'LOAD to CLK'
    assert all((b - a) * NS >= 1000 - eps for a, b in zip(clk_f, clk_f[1:])), 'CLK rate'
    assert len(load_f) == len(load_r)
    assert all((r - f) * NS >= 250 for f, r in zip(load_f, load_r)), 'LOAD width'
    for f in ldac_f:
        after = [r for r in ldac_r if r > f]
        assert not after or (after[0] - f) * NS >= 250, 'LDAC width'
        assert all(samples[k] & LOAD for k in (f, f - 1)), 'LDAC fell while LOAD was low'
    return clk_f, load_f


def dac_model(samples):
    """What the DAC of the datasheet does: a list of register writes and a
    list of output states, one per update."""
    shift, stored, outputs, writes, states = [], [None] * 4, [None] * 4, [], []
    for a, b in zip(samples, samples[1:]):
        if a & CLK and not b & CLK:
            shift = (shift + [bool(b & DATA)])[-11:]
        if a & LOAD and not b & LOAD:
            v = int(''.join(str(int(x)) for x in shift), 2)
            stored[v >> 9] = v & 0x1FF
            writes.append(v)
        if (a & LDAC or outputs != stored) and not b & LDAC:
            outputs = list(stored)
            states.append(list(outputs))
    return writes, states


def sigrok(samples):
    """The decoder's fields: commands as 11-bit values, then its messages."""
    cmds, updates, errors, part = [], [], [], {}
    for _, _, (ann, texts) in oracle.decode(SIGROK_ID, samples, CLOCK_HZ, CHANNELS,
                                            annotations=True):
        if ann == 0:
            part['dac'] = 'ABCD'.index(texts[-1])
        elif ann == 1:
            part['rng'] = int(texts[-1][1:]) - 1
        elif ann == 2:
            cmds.append(command(part['dac'], part['rng'], int(texts[-1])))
        elif ann in (6, 7):
            updates.append(('stored' if ann == 6 else 'direct', texts[-1]))
        elif ann == 8:
            updates.append(('all', texts[1]))
        elif ann == 9:
            errors.append(texts[0])
    return cmds, updates, errors


def volts(rng, value):
    return '%.2fV' % (3.3 * (value / 256) * (1 + rng))


@cocotb.test(skip=oracle is None)
async def chip_tlc5620_controller(dut):
    """Frames back to back at 1 MHz: direct writes with LDAC low, then all
    four registers with LDAC high and one update."""
    spi = await start_controller(dut)
    rng = random.Random(5620)
    direct = [command(0, 0, 0x00), command(3, 1, 0xFF), command(1, 0, 0xA5)] + \
        [command(rng.randrange(4), rng.randrange(2), rng.randrange(256)) for _ in range(3)]
    stored = [command(d, rng.randrange(2), rng.randrange(256)) for d in (2, 0, 3, 1)]
    words = [word(c) for c in direct] + \
        [word(c, 1, int(k == 3)) for k, c in enumerate(stored)]
    samples = await send(dut, spi, words)
    clk_f, load_f = check_timing(samples)
    assert len(clk_f) == 11 * len(words) and len(load_f) == len(words)
    periods = [(b - a) * NS for k, (a, b) in enumerate(zip(clk_f, clk_f[1:])) if k % 11 != 10]
    assert all(abs(p - 1000) < 1 for p in periods), 'not 1 MHz'

    writes, states = dac_model(samples)
    assert writes == direct + stored
    assert states[-1] == [next(c for c in stored if c >> 9 == d) & 0x1FF for d in range(4)]
    before = [c for c in direct]
    assert states[-2] == [next((c & 0x1FF for c in reversed(before) if c >> 9 == d), None)
                          for d in range(4)], 'the stored values came out early'

    cmds, updates, errors = sigrok(samples)
    assert cmds == direct + stored
    assert errors == []
    def text(c):
        return 'DAC%s=%s' % ('ABCD'[c >> 9], volts(c >> 8 & 1, c & 255))
    ends = {c >> 9: text(c) for c in stored}
    assert [u for u in updates if u[0] == 'direct'] == [('direct', text(c)) for c in direct]
    assert [u for u in updates if u[0] == 'stored'] == [('stored', text(c)) for c in stored]
    assert updates[-1] == ('all', ' '.join(ends[d] for d in range(4)))


@cocotb.test(skip=oracle is None)
async def chip_tlc5620_controller_negative(dut):
    """One wrong DATA bit changes the decoded value, a lost CLK pulse makes a
    short command, and early DATA fails the timing check."""
    spi = await start_controller(dut)
    cmd = command(2, 1, 0x3C)
    samples = await send(dut, spi, [word(cmd)])
    clk_f, _ = check_timing(samples)
    assert sigrok(samples)[0] == [cmd]
    bad = list(samples)
    for k in range(clk_f[7] - 20, clk_f[7] + 20):
        bad[k] ^= DATA
    assert sigrok(bad)[0] == [cmd ^ 1 << 3]
    assert dac_model(bad)[0] == [cmd ^ 1 << 3]
    lost = list(samples)
    for k in range(clk_f[4] - 40, clk_f[4] + 1):
        lost[k] &= ~CLK
    assert sigrok(lost)[2] == ['Command too short']
    late = list(samples)
    for k in range(clk_f[7] - 2, clk_f[7] + 20):
        late[k] ^= DATA
    try:
        check_timing(late)
    except AssertionError:
        pass
    else:
        raise AssertionError('the timing check accepted a 33 ns setup time')


async def start_dac(dut):
    spi = await reset(dut)
    spi._pin(2, 1)
    spi._pin(3, 1)
    prog = program('tlc5620_dac')
    await spi.write(prog.base, prog.words)
    await spi.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(1): 4})[0]])
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(prog.config(), 0x100, in_right=False, in_base=1))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 60)
    return spi


class Bus:
    """A controller at the datasheet's limits: DATA is right only from 50 ns
    before to 67 ns after the falling CLK edge, and wrong elsewhere. (The
    datasheet allows 50 ns after it; the program needs one clock more.)"""

    def __init__(self, dut, spi):
        self.dut, self.spi, self.samples = dut, spi, []

    async def hold(self, clocks):
        for _ in range(clocks):
            self.samples.append(self.spi.ui & 15)
            await ClockCycles(self.dut.clk, 1)

    async def frame(self, bits, phase=0):
        pin = self.spi._pin
        for b in bits:            # 60 clocks: 1 MHz
            pin(1, not b)
            pin(0, 1)
            await self.hold(27)
            pin(1, b)
            await self.hold(3)    # 50 ns setup
            pin(0, 0)
            await self.hold(4)    # 67 ns valid
            pin(1, not b)
            await self.hold(26)
        await self.hold(phase)
        pin(2, 0)                 # LOAD low for 250 ns
        await self.hold(15)
        pin(2, 1)

    async def ldac(self, clocks=15):
        self.spi._pin(3, 0)
        await self.hold(clocks)
        self.spi._pin(3, 1)


def bits_of(cmd, n=11):
    return [cmd >> (n - 1 - k) & 1 for k in range(n)]


class Reader:
    """Drains the RX FIFO all the time, two words to a read. An empty FIFO
    reads 0, which the program never sends."""

    def __init__(self, spi):
        self.spi, self.words, self.reads = spi, [], 0
        cocotb.start_soon(self.run())

    async def run(self):
        while True:
            got = await self.spi.read(host.engine_addr(1, host.RX_FIFO), 2)
            self.words += [w for w in got if w]
            self.reads += 1

    async def take(self, bus):
        """All words up to now."""
        now = self.reads
        while self.reads < now + 3:
            await bus.hold(20)
        words, self.words = self.words, []
        return words


def parse(w):
    """DAC program RX word: 'update', or (command, clocks, LDAC level)."""
    if w == UPDATE:
        return 'update'
    n = w.bit_length() - 4
    return (w >> 3) & 0x7FF, n, w >> 2 & 1


@cocotb.test(skip=oracle is None)
async def chip_tlc5620_dac(dut):
    """The chip as the DAC, at 1 MHz and the shortest pulses, on all phases
    of the engine's slot."""
    spi = await start_dac(dut)
    bus, reader = Bus(dut, spi), Reader(spi)
    rng = random.Random(9)
    sent = []
    await bus.hold(20)
    for k in range(8):
        cmd = command(rng.randrange(4), rng.randrange(2), rng.randrange(256))
        # A phase of 0 to 3 clocks against the slot, for LOAD and for LDAC.
        await bus.frame(bits_of(cmd), k // 2)
        if k % 2:                  # LDAC falls as LOAD rises: 0 ns is allowed
            await bus.ldac()
            (got, n, _), update = [parse(w) if w != UPDATE else w
                                   for w in await reader.take(bus)]
            assert (got, n, update) == (cmd, 11, UPDATE)
            sent.append(cmd)
        else:                      # the next frame at once, sent as two bytes
            after = command(rng.randrange(4), rng.randrange(2), rng.randrange(256))
            await bus.frame(bits_of(0b10101 << 11 | after, 16), k // 2)
            got = [parse(w) for w in await reader.take(bus)]
            assert got == [(cmd, 11, 1), (after, 16, 1)], (k, got)
            sent += [cmd, after]
    assert not (await spi.read(host.global_addr(host.G_IRQ_STATUS)))[0] >> 8, 'overflow'

    spi._pin(3, 0)                 # LDAC low: writes go straight to the output
    await bus.hold(40)
    cmd = command(1, 1, 0x5A)
    await bus.frame(bits_of(cmd))
    assert [parse(w) for w in await reader.take(bus)] == ['update', (cmd, 11, 0)]

    cmds, _, errors = sigrok(bus.samples)
    assert cmds == sent + [cmd] and errors == []


@cocotb.test(skip=oracle is None)
async def chip_tlc5620_dac_negative(dut):
    """A frame with a lost clock is reported as short by the chip and by
    sigrok, the next one is right, and a wrong bit is seen by both."""
    spi = await start_dac(dut)
    bus, reader = Bus(dut, spi), Reader(spi)
    cmd = command(2, 0, 0xC3)
    await bus.hold(20)
    await bus.frame(bits_of(cmd)[:10])
    await bus.frame(bits_of(cmd ^ 0x10))
    short, wrong = await reader.take(bus)
    assert short < 0x4000 and parse(short)[1] == 10
    assert parse(wrong) == (cmd ^ 0x10, 11, 1)
    cmds, _, errors = sigrok(bus.samples)
    assert errors == ['Command too short'] and cmds == [cmd ^ 0x10] != [cmd]
