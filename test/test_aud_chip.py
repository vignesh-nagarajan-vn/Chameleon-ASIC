"""AUD branch trace through the Tiny Tapeout pins (sealed list #36): the
target side (engine 0, on uo_out[5:0] with AUDRST on ui_in[0]) and the
receiver (engine 2, on uio[5:0]).

The expected nibbles, the target model and the timing come from the Renesas
SH7058 hardware manual, Rev. 3.0, sections 20.3 and 27.3.12."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'aud'
TARGET, RECEIVER = 0, 2
RECEIVER_BASE = 0x100
CHANNELS = {'audck': 0, 'naudsync': 1, 'audata3': 5, 'audata2': 4, 'audata1': 3,
            'audata0': 2}


def size(last, addr):
    """Nibbles to send: section 20.2.1, AUDATA1 and AUDATA0."""
    for n in (1, 2, 4):
        if last >> 4 * n == addr >> 4 * n:
            return n
    return 8


def cycles(last, addr, stop=None):
    """(AUDSYNC, AUDATA) at each AUDCK rise for one address."""
    n = size(last, addr)
    out = [(1, {1: 0x8, 2: 0x9, 4: 0xA, 8: 0xB}[n])]
    return out + [(0, addr >> 4 * k & 15) for k in range(n if stop is None else stop)]


def walk(rng, count):
    """Addresses that use every size, the first ones fixed."""
    out = [0x00000005, 0x0000004A, 0x0000FFF0, 0x80001234, 0x80001234, 0x80001200]
    while len(out) < count:
        n = rng.choice((1, 2, 4, 8))
        out.append((out[-1] ^ rng.getrandbits(4 * n)) & 0xFFFFFFFF)
    return out


async def start(dut, target_div=None, receiver=False):
    spi = await reset(dut)
    spi._pin(0, 1)                        # AUDRST high
    dut.uio_in.value = 0x13
    folder = os.path.join(ROOT, 'programs', 'aud')
    if receiver:
        await spi.write(host.xbar_in_addr(RECEIVER), [host.input_selects(
            [host.in_pin_uio(k) for k in range(6)])])
        prog = asm.assemble_file(os.path.join(folder, 'aud_receive.cham'),
                                 base=RECEIVER_BASE)[0]
        await spi.write(prog.base, prog.words)
        await spi.write(host.engine_addr(RECEIVER, host.CFG0),
                        host.cfg_words(prog.config(), 0x100))
        await spi.write(host.engine_addr(RECEIVER, host.CONTROL), [host.CTRL_START])
    if target_div:
        prog = asm.assemble_file(os.path.join(folder, 'aud_target.cham'))[0]
        await spi.write(prog.base, prog.words)
        await spi.write(host.engine_addr(TARGET, host.CFG0),
                        host.cfg_words(prog.config(), target_div, out_base=2))
        await spi.write(host.engine_addr(TARGET, host.CONTROL), [host.CTRL_START])
        await ClockCycles(dut.clk, 200)
    return spi


def to_receiver(s):
    """uio[5:0] from uo_out[5:0]: AUDATA on 3:0, AUDSYNC 4, AUDCK 5."""
    return s >> 2 & 15 | (s >> 1 & 1) << 4 | (s & 1) << 5


class Recorder:
    """uo_out[5:0] once per clock, wired to the receiver's pins."""

    def __init__(self, dut):
        self.dut, self.samples = dut, []
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        while True:
            await FallingEdge(self.dut.clk)
            s = int(self.dut.uo_out.value) & 0x3F
            self.samples.append(s)
            self.dut.uio_in.value = to_receiver(s)


def rises(samples):
    return [k for k in range(1, len(samples)) if samples[k] & 1 and not samples[k - 1] & 1]


def bus_cycles(samples):
    """(AUDSYNC, AUDATA) as they are one clock before each AUDCK rise."""
    return [(samples[k - 1] >> 1 & 1, samples[k - 1] >> 2 & 15) for k in rises(samples)]


def bursts(samples):
    """The cycles between idle ones, one list per burst."""
    out, now = [], []
    for c in bus_cycles(samples):
        if c == (1, 3):
            if now:
                out.append(now)
            now = []
        else:
            now.append(c)
    return out + ([now] if now else [])


def check_clock(samples, period):
    """AUDCK never stops: every period and a 40 to 60 % duty cycle. AUDATA
    and AUDSYNC change together, only right after a rise."""
    up = rises(samples)
    assert all(b - a == period for a, b in zip(up, up[1:])), 'AUDCK period'
    for a, b in zip(up, up[1:]):
        high = sum(s & 1 for s in samples[a:b])
        assert 0.4 * period <= high <= 0.6 * period, high
        moves = [k - a for k in range(a + 1, b + 1)
                 if (samples[k] ^ samples[k - 1]) & 0x3E]
        assert len(moves) <= 1 and all(1 <= m <= period // 4 + 4 for m in moves), moves


def addresses(samples):
    """What sigrok reads."""
    out = oracle.decode(SIGROK_ID, samples, CLOCK_HZ, CHANNELS, annotations=True)
    return [int(texts[0], 16) for _, _, (_, texts) in out]


async def drained(spi, dut, engine=TARGET):
    while (await spi.read(host.engine_addr(engine, host.FIFO_STATUS)))[0] & 3:
        pass
    await ClockCycles(dut.clk, 16 * 24)


@cocotb.test(skip=oracle is None)
async def chip_aud_target(dut):
    """Addresses of every size at 3.75 MHz, and AUDRST."""
    rng = random.Random(36)
    spi = await start(dut, 0x100)
    rec = Recorder(dut)
    trace = walk(rng, 14)
    for addr in trace:
        await spi.write(host.engine_addr(TARGET, host.TX_FIFO), [addr])
    await drained(spi, dut)
    want, last = [], 0
    for addr in trace:
        want.append(cycles(last, addr))
        last = addr
    assert {len(w) for w in want} == {2, 3, 5, 9}
    got = bursts(rec.samples)
    assert got == want, [(g, w) for g, w in zip(got, want) if g != w][:2]
    check_clock(rec.samples, 16)
    assert addresses(rec.samples) == trace

    # AUDRST sets the address to compare with back to 0.
    spi._pin(0, 0)
    await ClockCycles(dut.clk, 300)
    begin = len(rec.samples)
    await spi.write(host.engine_addr(TARGET, host.TX_FIFO), [0x7])
    await ClockCycles(dut.clk, 500)
    assert bursts(rec.samples[begin:]) == [], 'output during AUDRST'
    spi._pin(0, 1)
    await drained(spi, dut)
    rec.task.cancel()
    assert bursts(rec.samples[begin:]) == [[(1, 0x8), (0, 0x7)]]


@cocotb.test(skip=oracle is None)
async def chip_aud_successive_branches(dut):
    """A branch during the output of an address cuts it off, and the next one
    is compared with the last full address (figure 20.3)."""
    spi = await start(dut, 0x100, receiver=True)
    # Slower than SPI, so that words arrive while an address goes out.
    await spi.write(host.engine_addr(TARGET, host.CONTROL), [host.CTRL_STOP])
    await spi.write(host.engine_addr(TARGET, host.CFG0) + 2, [0x800])
    await spi.write(host.engine_addr(TARGET, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 1000)
    rec = Recorder(dut)
    tx = host.engine_addr(TARGET, host.TX_FIFO)
    await spi.write(tx, [0x12345678])
    await ClockCycles(dut.clk, 128 * 20)
    # Two words at once: the second cuts off the first.
    await spi.write(tx, [0xFEDCBA98, 0x1234ABCD])
    await ClockCycles(dut.clk, 128 * 26)
    await spi.write(tx, [0x1234ABC0])
    await ClockCycles(dut.clk, 128 * 12)
    rec.task.cancel()
    got = bursts(rec.samples)
    assert got[0] == cycles(0, 0x12345678)
    cut = got[1]
    assert 2 <= len(cut) < 9 and cut == cycles(0x12345678, 0xFEDCBA98, len(cut) - 1), cut
    assert got[2:] == [cycles(0x12345678, 0x1234ABCD), cycles(0x1234ABCD, 0x1234ABC0)]
    check_clock(rec.samples, 128)
    full = [0x12345678, 0x1234ABCD, 0x1234ABC0]
    assert addresses(rec.samples) == full
    rx = await spi.read(host.engine_addr(RECEIVER, host.RX_FIFO), 2)
    assert rx == full[:2]


async def target_model(dut, rng, stream, delay, period=30, record=None):
    """An SH7058 on the receiver's pins: AUDCK with a 40 to 60 % duty cycle,
    AUDATA and AUDSYNC wrong until `delay` clocks after each rise."""
    before = (1, 3)
    for sync, data in stream:
        high = rng.randrange(-(-period * 2 // 5), period * 3 // 5 + 1)
        for k in range(period):
            s = sync, data
            if k < delay:
                s = before if k == 0 else (sync, data ^ 15)
            word = int(k < high) | s[0] << 1 | s[1] << 2
            dut.uio_in.value = to_receiver(word)
            if record is not None:
                record.append(word)
            await FallingEdge(dut.clk)
        before = sync, data


async def collect(spi, got):
    status, rx = (host.engine_addr(RECEIVER, r) for r in (host.FIFO_STATUS, host.RX_FIFO))
    while True:
        n = (await spi.read(status))[0] >> 2 & 3
        if n:
            got += await spi.read(rx, n)


@cocotb.test(skip=oracle is None)
async def chip_aud_receiver(dut):
    """The receiver against the target model at 2 MHz, data 0 and 40 ns
    after the clock, with cut-off addresses in the forms of figure 20.3."""
    rng = random.Random(37)
    spi = await start(dut, receiver=True)
    got, want, last, samples = [], [], 0, []
    reading = cocotb.start_soon(collect(spi, got))
    trace = walk(rng, 14)
    for k, addr in enumerate(trace):
        stream = [(1, 3)] * 2
        if k % 4 == 3:                    # cut off, no idle cycle after it
            other = addr ^ 0xF0000000
            stream += cycles(last, other, rng.randrange(1, 7))
        stream += cycles(last, addr) + [(1, 3)] * rng.choice((1, 60))
        await target_model(dut, rng, stream, delay=2 if k % 2 else 0, record=samples)
        want.append(addr)
        last = addr
        if k % 2:                         # time for the host to read
            await target_model(dut, rng, [(1, 3)] * 60, 0, record=samples)
    await ClockCycles(dut.clk, 3000)
    reading.cancel()
    assert got == want, [hex(g) for g in got]
    assert addresses(samples) == want


@cocotb.test(skip=oracle is None)
async def chip_aud_both(dut):
    """Target and receiver engines wired together at 2.5 MHz."""
    spi = await start(dut, 0x180, receiver=True)
    rec = Recorder(dut)
    trace = walk(random.Random(38), 12)
    got = []
    for k in range(0, len(trace), 2):
        for addr in trace[k:k + 2]:
            await spi.write(host.engine_addr(TARGET, host.TX_FIFO), [addr])
        await drained(spi, dut)
        got += await spi.read(host.engine_addr(RECEIVER, host.RX_FIFO), 2)
    rec.task.cancel()
    assert got == trace, [hex(g) for g in got]
    assert addresses(rec.samples) == trace
    check_clock(rec.samples, 24)
    assert (await spi.read(host.engine_addr(RECEIVER, host.FIFO_STATUS)))[0] >> 2 & 3 == 0


@cocotb.test(skip=oracle is None)
async def chip_aud_negative(dut):
    """A flipped AUDATA bit and an AUDSYNC that ends early are reported by
    sigrok and by the receiver engine."""
    rng = random.Random(39)
    spi = await start(dut, 0x100, receiver=True)
    rec = Recorder(dut)
    await spi.write(host.engine_addr(TARGET, host.TX_FIFO), [0x89ABCDEF])
    await drained(spi, dut)
    rec.task.cancel()
    good = rec.samples
    assert addresses(good) == [0x89ABCDEF]
    first = next(i for i, c in enumerate(bus_cycles(good)) if c[0] == 0)
    at = rises(good)[first + 2]           # the third nibble, 0xD
    flipped, short = list(good), list(good)
    for k in range(at - 8, at + 1):
        flipped[k] ^= 1 << 3
    assert addresses(flipped) == [0x89ABCFEF]
    for k in range(at - 8, len(short)):
        short[k] |= 2
    assert addresses(short) == [], 'an address with two nibbles missing'

    # The same two faults on the receiver's pins, then a good address.
    await spi.write(host.engine_addr(RECEIVER, host.CONTROL),
                    [host.CTRL_START | host.CTRL_FIFO_CLEAR])
    stream = cycles(0, 0x89ABCDEF)
    stream[3] = (0, 0xF)
    idle = [(1, 3)] * 4
    await target_model(dut, rng, idle + stream + idle, 2)
    await target_model(dut, rng, cycles(0x89ABCFEF, 0x12345678, 7) + idle, 2)
    await target_model(dut, rng, cycles(0x89ABCFEF, 0x89ABCFE0) + idle, 2)
    rx = await spi.read(host.engine_addr(RECEIVER, host.RX_FIFO), 2)
    assert rx == [0x89ABCFEF, 0x89ABCFE0], [hex(r) for r in rx]
    assert (await spi.read(host.engine_addr(RECEIVER, host.FIFO_STATUS)))[0] >> 2 & 3 == 0
