# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/ps2, written from the PS/2 interface
description (IBM PS/2 technical reference) and the README without seeing the
firmware or its first tests. docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, SHORT, Pads, cases, host, load, now_ps, program, push, reset, seeded,
                   spawn, start)

E = 1


class Port:
    """The host's end: takes DATA on every falling edge of CLK."""

    def __init__(self, pads):
        self.pads = pads
        self.bits, self.bytes, self.faults = [], [], []
        self.high = []                                 # every high time inside a frame, us
        self.fall, self.rise, self.data, self.first = 0, 0, 0, None
        pads.watch.append(self.saw)

    def between(self, what, us, low, high):
        if not low - 0.05 <= us <= high + 0.05:
            self.faults.append('%s of %.2f us' % (what, us))

    def saw(self, net, level):
        t = now_ps()
        if net == 'data':
            if self.bits and not self.pads.level['clk']:
                self.faults.append('DATA changed while CLK was low')
            if self.bits:
                self.between('DATA after CLK rose', (t - self.rise) / 1e6, 5, 25)
            self.data = t
        elif any(self.pads.pull['clk'].values()) or not self.pads.driven['clk'][-1][0] == t:
            return                                     # the host itself
        elif level == 0:
            if self.bits:
                self.high.append((t - self.rise) / 1e6)
                self.between('CLK high', self.high[-1], 25, 50)
            else:
                self.first = t
            if t - self.data < 5_000_000:
                self.faults.append('DATA setup')
            self.fall = t
            self.bits.append(self.pads.level['data'])
            if len(self.bits) == 11:
                b, self.bits = self.bits, []
                value = sum(v << k for k, v in enumerate(b[1:9]))
                if b[0] or not b[10] or (sum(b[1:10])) % 2 == 0:
                    self.faults.append('bad frame %s' % b)
                self.bytes.append(value)
        else:
            self.between('CLK low', (t - self.fall) / 1e6, 30, 50)
            self.rise = t


async def setup(dut):
    spi = await reset(dut)
    pads = Pads(dut, {'clk': [0], 'data': [1]})
    pin = host.in_pin_uio
    await spi.write(host.xbar_in_addr(E), [host.input_selects([pin(0), pin(1)])])
    await load(spi, E, program('ps2/ps2_device.cham'), 0x3840, out_base=1, in_base=0)
    await start(spi, E)
    spawn(pads.run())
    port = Port(pads)
    await Timer(5_000_000, 'ps')
    assert pads.level == {'clk': 1, 'data': 1}
    return spi, pads, port


async def arrive(port, n):
    for _ in range(5000):
        if len(port.bytes) >= n:
            break
        await Timer(1_000_000, 'ps')
    await Timer(40_000_000, 'ps')


@cocotb.test(skip=GATES)
async def chip_indep_ps2_bytes(dut):
    """Random bytes with every kind of parity, singly and in a row."""
    rng = seeded(dut, 'ps2_bytes')
    spi, pads, port = await setup(dut)
    want = [0x00, 0xFF, 0x80, 0x01] + [rng.randrange(256) for _ in range(cases(6))]
    for b in want:
        await push(spi, E, b)
        if rng.random() < 0.3:
            await Timer(rng.randrange(900_000), 'ns')
    await arrive(port, len(want))
    assert port.bytes == want and not port.faults, (port.bytes, want, port.faults[:5])
    dut._log.info('%d bytes', len(want))


@cocotb.test(skip=GATES, expect_fail=True)     # FV-06
async def chip_indep_ps2_clock(dut):
    """CLK is high for 30 to 50 us in every bit of a frame."""
    seeded(dut, 'ps2_clock')
    spi, pads, port = await setup(dut)
    for b in (0x00, 0x5A):
        await push(spi, E, b)
    await arrive(port, 2)
    dut._log.info('CLK high in us: %s', [round(x, 1) for x in port.high])
    assert min(port.high) >= 29.9, 'CLK high for %.1f us' % min(port.high)


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_ps2_inhibit(dut):
    """The host holds CLK low between frames: nothing is sent or lost, and
    the device lets go of both lines."""
    rng = seeded(dut, 'ps2_inhibit')
    spi, pads, port = await setup(dut)
    waits = []
    for k in range(cases(4)):
        pads.set('clk', 'host', 0)
        b = rng.randrange(256)
        await push(spi, E, b)
        await Timer(rng.randrange(100, 300), 'us')
        assert not port.bits and pads.level['data'] == 1, 'the device drives DATA while inhibited'
        pads.set('clk', 'host', 1)
        t = now_ps()
        await arrive(port, k + 1)
        assert len(port.bytes) == k + 1 and port.bytes[k] == b and not port.faults, port.faults[:5]
        waits.append((port.first - t) / 1e6)
    dut._log.info('first CLK edge %.1f to %.1f us after the release', min(waits), max(waits))


@cocotb.test(skip=GATES, expect_fail=True)     # FV-07
async def chip_indep_ps2_after_inhibit(dut):
    """CLK must be high for 50 us before the device starts a frame."""
    seeded(dut, 'ps2_after_inhibit')
    spi, pads, port = await setup(dut)
    pads.set('clk', 'host', 0)
    await push(spi, E, 0x1C)
    await Timer(150, 'us')
    pads.set('clk', 'host', 1)
    t = now_ps()
    await arrive(port, 1)
    assert port.bytes == [0x1C]
    assert port.first - t >= 49_900_000, 'starts after %.1f us' % ((port.first - t) / 1e6)
