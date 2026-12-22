# SPDX-License-Identifier: Apache-2.0
"""Independent tests of uart_tx, uart_rx and lane_uart, written from the 8N1
format and the READMEs without seeing the programs or their first tests.
docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer, ValueChange

from indep import (GATES, CLOCK_PS, SHORT, cases, host, levels, load, now_ps, pop, program, push,
                   reset, seeded, spawn, start)

CLOCK_HZ = 1e12 / CLOCK_PS
TX, RX = 0, 1


class Wire:
    """uo_out[0] as [(time, level)] and ui_in[0] as a line to drive."""

    def __init__(self, dut, spi):
        self.dut, self.spi = dut, spi
        self.log = [(now_ps(), self.out())]
        spi._pin(0, 1)
        spawn(self.watch())

    def out(self):
        return int(self.dut.uo_out.value) & 1

    async def watch(self):
        while True:
            await ValueChange(self.dut.uo_out)
            if self.out() != self.log[-1][1]:
                self.log.append((now_ps(), self.out()))

    async def play(self, levels, bit):
        """Drive levels, `bit` ps each."""
        t = now_ps()
        for i, v in enumerate(levels):
            self.spi._pin(0, v)
            await Timer(max(1, round(t + (i + 1) * bit) - now_ps()), 'ps')

    def frames(self, bit, since, slack=2.5):
        """Decode 8N1 from the pin: [(start, byte)]. Every edge must be within
        `slack` clocks of its place, counted from the start bit."""
        log = [e for e in self.log[1:] if e[0] > since]
        out, busy = [], 0
        for t, v in log:
            if t < busy:
                continue
            assert v == 0, 'a rising edge between frames'
            edges = [(a, b) for a, b in self.log if t <= a < t + 9.5 * bit]
            for a, _ in edges:
                off = (a - t + bit / 2) % bit - bit / 2
                assert abs(off) < slack * CLOCK_PS, 'an edge %d ps from its place' % off
            bits = [[b for a, b in edges if a <= t + (k + 0.5) * bit][-1] for k in range(10)]
            assert bits[0] == 0 and bits[9] == 1, bits
            out.append((t, sum(b << k for k, b in enumerate(bits[1:9]))))
            busy = t + 9.5 * bit
        return out


def frame(byte, stop=1):
    return [0] + [byte >> k & 1 for k in range(8)] + [stop]


def div(baud, ticks):
    return round(CLOCK_HZ / (4 * ticks * baud) * 256)


@cocotb.test(skip=GATES)
async def chip_indep_uart_tx(dut):
    """Random bytes at several rates, singly and as fast as the FIFO allows."""
    rng = seeded(dut, 'uart_tx')
    rates = [9600, 115200, 1_000_000, 3_000_000, 7_500_000]
    for baud in [1_000_000] if SHORT else rates:
        spi = await reset(dut)
        d = div(baud, 2)
        bit = 4 * 2 * d / 256 * CLOCK_PS
        assert abs(bit * baud / 1e12 - 1) < 0.01
        await load(spi, TX, program('uart_tx/uart_tx.cham'), d, pull_bits=8)
        await start(spi, TX)
        await Timer(1_000_000, 'ps')
        wire = Wire(dut, spi)
        assert wire.log[0][1] == 1, 'the line does not idle high'
        want = [rng.choice([0, 0xFF, 0x55, 0xAA, rng.randrange(256)])
                for _ in range(cases(3 if baud < 1e5 else 30))]
        for b in want:
            await push(spi, TX, b | rng.getrandbits(24) << 8)     # only 7:0 count
            if rng.random() < 0.3:
                await Timer(round(rng.random() * 15 * bit), 'ps')
        await Timer(round(35 * bit), 'ps')
        got = wire.frames(bit, 0, 4.5)     # a fractional DIV moves edges by one slot
        assert [b for _, b in got] == want, (baud, got, want)
        for (a, _), (b, _) in zip(got, got[1:]):
            assert b - a > 10 * bit - 4.5 * CLOCK_PS, 'a short stop bit'


async def listen(wire, rng, collect, items, bit):
    """Send (byte, stop, extra low bits, idle bits) and return the RX words."""
    out, done = [], []

    async def reader():
        while not done:
            out.extend(await collect())
        out.extend(await collect())
    task = cocotb.start_soon(reader())
    for byte, stop, low, idle in items:
        await wire.play(frame(byte, stop) + [0] * low, bit)
        wire.spi._pin(0, 1)
        if idle:
            await Timer(round(idle * bit), 'ps')
    await Timer(round(15 * bit), 'ps')
    done.append(1)
    await task
    return out


@cocotb.test(skip=GATES)
async def chip_indep_uart_rx(dut):
    """Random bytes back to back or with gaps of any length, framing errors
    and breaks, from a sender up to 2% off."""
    rng = seeded(dut, 'uart_rx')
    for baud in [500_000] if SHORT else [9600, 115200, 500_000, 1_000_000]:
        spi = await reset(dut)
        d = div(baud, 4)
        await load(spi, RX, program('uart_rx/uart_rx.cham'), d, autopush=True)
        await spi.write(host.xbar_in_addr(RX), [host.input_selects([host.in_pin_ui(0)])])
        wire = Wire(dut, spi)
        await Timer(1_000_000, 'ps')
        await start(spi, RX)
        for off in (0.98, 1.0, 1.02):
            bit = 16 * d / 256 * CLOCK_PS * off
            items = []
            for _ in range(cases(2 if baud < 1e5 else 25)):
                bad = rng.random() < 0.15
                items.append((rng.choice([0, 0xFF, 0x80, rng.randrange(256)]), int(not bad),
                              rng.randrange(0, 30) if bad else 0,
                              rng.uniform(1.5, 9) if bad or rng.random() < 0.3 else 0))
                # The host's SPI needs 26 us for a word. A full RX FIFO stalls the
                # receiver, and the next byte is then sampled late (README).
                if baud >= 5e5 and len(items) % (3 if baud == 5e5 else 2) == 0:
                    items[-1] = (*items[-1][:3], 60 + rng.random())

            async def collect():
                return await pop(spi, RX)
            got = await listen(wire, rng, collect, items, bit)
            want = [b | (not s) << 8 for b, s, _, _ in items]
            assert got == want, (baud, off, [hex(w) for w in got], items)


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_uart_rx_rates(dut):
    """How far off a sender can be, at 16 or more phases of the start edge. The
    README names 1%; what works beyond that is reported."""
    rng = seeded(dut, 'uart_rx_rates')
    spi = await reset(dut)
    d = div(500_000, 4)
    await load(spi, RX, program('uart_rx/uart_rx.cham'), d, autopush=True)
    await spi.write(host.xbar_in_addr(RX), [host.input_selects([host.in_pin_ui(0)])])
    wire = Wire(dut, spi)
    await Timer(1_000_000, 'ps')
    await start(spi, RX)
    good = []

    async def collect():
        return await pop(spi, RX)
    for off in [x / 2 for x in range(-10, 15)]:
        bit = 16 * d / 256 * CLOCK_PS / (1 + off / 100)
        items = []
        n = max(16, cases(16))
        for k in range(n):
            # A fast sender shows in the last data bit, a slow one in the stop bit.
            items.append((rng.choice([0x00, 0x7F]), 1, 0, 12 + (k + rng.random()) / n))
        if await listen(wire, rng, collect, items, bit) == [b for b, *_ in items]:
            good.append(off)
    dut._log.info('sender offsets that work, percent: %s', good)
    assert all(k in good for k in (-1, 0, 1)), good


async def lane_setup(dut, ldiv, div_tx=0x100, div_rx=0x100):
    """Lane 0 sends on uo_out[0], lane 1 receives from ui_in[0]. NRZ needs no
    register but LDIV, and the sync pattern: a 1 and then the start bit."""
    spi = await reset(dut)
    await spi.write(host.lane_addr(0, host.L_DIV), [ldiv])
    await spi.write(host.lane_addr(1, host.L_DIV), [ldiv])
    await spi.write(host.lane_addr(1, host.L_SYNC), [host.lane_sync(0b10, 2)])
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0))])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])
    tx = program('lane_uart/lane_uart_tx.cham')
    rx = program('lane_uart/lane_uart_rx.cham', tx.base + len(tx.words))
    wire = Wire(dut, spi)
    await load(spi, TX, tx, div_tx)
    await load(spi, RX, rx, div_rx, in_right=False, autopush=True, push_bits=8)
    await start(spi, TX)
    await start(spi, RX)
    # The sync pattern needs one idle bit before the first start bit.
    await Timer(2_000_000 + round(3 * ldiv / 256 * CLOCK_PS), 'ps')
    wire.log = [(now_ps(), wire.out())]
    assert wire.log[0][1] == 1
    return spi, wire


@cocotb.test(skip=GATES)
async def chip_indep_lane_uart_tx(dut):
    """The lane transmitter at whole and fractional bit times."""
    rng = seeded(dut, 'lane_uart_tx')
    for clocks in [130.21] if SHORT else [8.68, 20, 60, 130.21, 520.83]:
        ldiv = round(clocks * 256)
        bit = ldiv / 256 * CLOCK_PS
        spi, wire = await lane_setup(dut, ldiv)
        want = [rng.randrange(256) for _ in range(cases(20))]
        for b in want:
            await push(spi, TX, 1 << 9 | b << 1)
        await Timer(round(75 * bit), 'ps')
        got = wire.frames(bit, 0)
        assert [b for _, b in got] == want, (clocks, got, want)


@cocotb.test(skip=GATES)
async def chip_indep_lane_uart_rx(dut):
    """The lane receiver: back to back and with gaps, senders 2% off, and an
    engine that runs slowly."""
    rng = seeded(dut, 'lane_uart_rx')
    for clocks, engine in [(130.21, 0x100)] if SHORT else [
            (60, 0x100), (130.21, 0x100), (520.83, 0x700)]:
        ldiv = round(clocks * 256)
        spi, wire = await lane_setup(dut, ldiv, div_rx=engine)
        for off in (0.98, 1.0, 1.02):
            # At 1 Mbaud the host's SPI is slower than the line.
            items = [(rng.randrange(256), 1, 0, rng.uniform(0, 6) * rng.randrange(2) +
                      (60 if clocks < 100 and k % 2 else 0)) for k in range(cases(20))]

            async def collect():
                return await pop(spi, RX)
            got = await listen(wire, rng, collect, items, ldiv / 256 * CLOCK_PS * off)
            want = [b for b, *_ in items]
            assert got == want, (
                clocks, off, [hex(w) for w in got], [hex(w) for w in want])
        assert (await levels(spi, RX))[1] == 0
