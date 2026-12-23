"""Cross test of programs/tlc5620, written without reading the program or its
first test (docs/prereg/cross-test-brief.md). Source: general knowledge of the
TI TLC5620 datasheet (not opened in this session) and the program's README."""

import cocotb

from test import reset
from blind_bench import Bench, out, ui, rng
from chameleon import host

CLK, DATA, LOAD, LDAC = range(4)


def word(cmd, ldac=0, pulse=0):
    return ldac << 15 | cmd << 4 | pulse << 3


def dac(b):
    """A TLC5620 fed from the recording: [(us, outputs)] after each change,
    with the time limits in us checked on the way."""
    regs, outs, log, shift, clocks = [0] * 4, [0] * 4, [], 0, 0
    last = {}
    start = b.begin
    t0, level = start, None
    for t, v in b.trace:
        t = t * b.scale / 1e6
        if t < start or level is None:
            level = v
            continue
        fell, rose = level & ~v, v & ~level
        if (fell | rose) >> DATA & 1:
            assert t - last.get('clkf', -9) >= 0.05, 'hold'
        if fell >> CLK & 1:
            assert t - last.get(DATA, -9) >= 0.05, 'setup'
            assert v >> LOAD & 1, 'CLK moves while LOAD is low'
            assert t - last.get('clkf', -9) >= 0.99, 'above 1 MHz'
            shift, clocks = (shift << 1 | v >> DATA & 1) & 0x7FF, clocks + 1
            last['clkf'] = t
        if fell >> LOAD & 1:
            assert t - last['clkf'] >= 0.05
            assert clocks == 11, clocks
            clocks = 0
        for p in (LOAD, LDAC):
            if rose >> p & 1 and p in last:
                assert t - last[p] >= 0.25, 'LOAD or LDAC too short'
        if rose >> CLK & 1:
            assert t - last.get(LOAD, -9) >= 0.05
        if not v >> LOAD & 1:
            regs[shift >> 9] = (shift >> 8 & 1, shift & 0xFF)
        if not v >> LDAC & 1 and outs != regs:
            outs = list(regs)
            log.append(outs)
        for p in range(4):
            if (fell | rose) >> p & 1:
                last[p] = t
        level = v
    return log


@cocotb.test()
async def cross_tlc5620_mixed_updates(dut):
    """Stored writes, updates and direct writes in every order, queued without
    a pause: the outputs must step exactly as the LDAC rule says."""
    r = rng('mixed')
    b = Bench(dut, await reset(dut))
    await b.load(0, 'tlc5620/tlc5620_controller.cham', 0.25, outs=[out(k) for k in range(4)],
                 out_right=False, pull_bits=16, side_base=0, out_base=1)
    await b.start(0)
    regs, outs, want, words = [0] * 4, [0] * 4, [], []
    kinds = [(1, 0), (1, 1), (1, 0), (0, 0), (0, 0), (1, 1), (1, 0), (1, 0), (0, 0), (1, 1)]
    for k, (ldac, pulse) in enumerate(kinds):
        cmd = [0x7FF, 0x000][k] if k < 2 else r.randrange(1 << 11)
        words.append(word(cmd, ldac, pulse))
        if ldac == 0 and outs != regs:       # LDAC falls as the frame begins
            outs = list(regs)
            want.append(outs)
        regs[cmd >> 9] = (cmd >> 8 & 1, cmd & 0xFF)
        if (ldac == 0 or pulse) and outs != regs:
            outs = list(regs)
            want.append(outs)
    await b.put(0, words)
    await b.wait(40)
    assert dac(b) == want


@cocotb.test()
async def cross_tlc5620_dac_edges(dut):
    """A frame cut off and begun again without LOAD, irregular clocks, a pause
    in the middle, and two updates with no write between them."""
    r = rng('edges')
    b = Bench(dut, await reset(dut))
    pins = [ui(k) for k in range(4)]
    for p, v in zip(pins, (0, 0, 1, 1)):
        b.drive(p, v)
    await b.spi.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(1): 4})[0]])
    await b.load(0, 'tlc5620/tlc5620_dac.cham', 0.0666667, ins=pins, in_right=False, in_base=1)
    await b.start(0)

    async def bits(value, n):
        for i in range(n):
            b.drive(pins[CLK], 1)
            b.drive(pins[DATA], value >> (n - 1 - i) & 1)
            await b.wait(r.choice([0.5, 0.51, 0.7, 1.9]))
            b.drive(pins[CLK], 0)
            await b.wait(r.choice([0.5, 0.53, 0.9, 3]))

    async def low(pin, us=0.25):
        b.drive(pins[pin], 0)
        await b.wait(us)
        b.drive(pins[pin], 1)
        await b.wait(0.3)

    for _ in range(3):
        cmd = r.randrange(1 << 11)
        await bits(r.randrange(32), 5)       # given up, no LOAD
        await b.wait(5)
        await bits(cmd, 11)
        await low(LOAD)
        w, = await b.get(0, 1, 100)
        assert w >> 3 & 0x7FF == cmd and w >> 2 & 1 == 1, hex(w)
        assert w.bit_length() - 4 == 16, hex(w)
    await low(LDAC)
    await b.wait(1)
    await low(LDAC)
    assert await b.get(0, 2, 100) == [0xFFFFF2FB] * 2
    cmd = r.randrange(1 << 11)
    b.drive(pins[LDAC], 0)
    await b.wait(2)
    await bits(cmd, 11)
    await low(LOAD)
    got = await b.get(0, 2, 100)
    assert got[0] == 0xFFFFF2FB and got[1] >> 3 & 0x7FF == cmd and not got[1] >> 2 & 1, got


@cocotb.test()
async def cross_tlc5620_dac_frame_after_ldac(dut):
    """FV-14: a frame at 1 MHz whose first CLK rises 50 ns after LDAC does. The
    DAC side lost the first bit and reported 10 clocks. The data sheet
    (SLAS081E, recommended operating conditions) sets no time from LDAC to
    CLK."""
    b = Bench(dut, await reset(dut))
    pins = [ui(k) for k in range(4)]
    for p, v in zip(pins, (0, 0, 1, 1)):
        b.drive(p, v)
    await b.spi.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(1): 4})[0]])
    await b.load(0, 'tlc5620/tlc5620_dac.cham', 0.0666667, ins=pins, in_right=False, in_base=1)
    await b.start(0)
    await b.wait(2)
    b.drive(pins[LDAC], 0)
    await b.wait(0.25)
    b.drive(pins[LDAC], 1)
    await b.wait(0.05)
    for i in range(11):
        b.drive(pins[CLK], 1)
        b.drive(pins[DATA], 0x2A5 >> (10 - i) & 1)
        await b.wait(0.5)
        b.drive(pins[CLK], 0)
        await b.wait(0.5)
    b.drive(pins[LOAD], 0)
    await b.wait(0.25)
    b.drive(pins[LOAD], 1)
    got = await b.get(0, 2, 100)
    assert got[0] == 0xFFFFF2FB
    assert got[1].bit_length() - 4 == 11 and got[1] >> 3 & 0x7FF == 0x2A5, hex(got[1])


# Added with the fix, by a session that had read the program.
@cocotb.test()
async def cross_tlc5620_dac_ldac_near_clk(dut):
    """FV-14 at every distance: LDAC falls, or rises, 0 to 950 ns before the
    first CLK edge of a frame, and in the middle of one. The data sheet sets
    no limit for either. Every bit and every update must be reported."""
    r = rng('ldac near clk')
    b = Bench(dut, await reset(dut))
    pins = [ui(k) for k in range(4)]
    for p, v in zip(pins, (0, 0, 1, 1)):
        b.drive(p, v)
    await b.spi.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(1): 4})[0]])
    await b.load(0, 'tlc5620/tlc5620_dac.cham', 0.0666667, ins=pins, in_right=False, in_base=1)
    await b.start(0)
    await b.wait(2)
    level = 1
    for k in range(40):
        gap, at = k // 2 * 0.05, r.choice((0, 0, r.randrange(1, 11)))
        cmd = r.randrange(1 << 11)
        for i in range(11):
            if i == at:                      # while CLK is low
                level ^= 1
                b.drive(pins[LDAC], level)
                await b.wait(gap)
            b.drive(pins[CLK], 1)
            b.drive(pins[DATA], cmd >> (10 - i) & 1)
            await b.wait(0.5)
            b.drive(pins[CLK], 0)
            await b.wait(0.5)
        b.drive(pins[LOAD], 0)
        await b.wait(0.25)
        b.drive(pins[LOAD], 1)
        got = await b.get(0, 1 if level else 2, 100)
        if not level:
            assert got.pop(0) == 0xFFFFF2FB, (k, gap, at)
        w = got[0]
        assert (w.bit_length() - 4, w >> 3 & 0x7FF, w >> 2 & 1) == (11, cmd, level), (k, gap, at, hex(w))
