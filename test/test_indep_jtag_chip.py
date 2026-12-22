# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/jtag, written from IEEE 1149.1 and the
README without seeing the firmware or its first tests.
docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, Pads, cases, host, load, now_ps, program, push, reset, seeded, spawn,
                   start, wait_pop)

E = 1
TCK, TMS, TDI, TDO = 0, 1, 2, 3

# Next TAP state for TMS 0 and 1 (IEEE 1149.1 figure 6-1).
NEXT = {'reset': ('idle', 'reset'), 'idle': ('idle', 'sel dr'),
        'sel dr': ('cap dr', 'sel ir'), 'cap dr': ('shift dr', 'exit1 dr'),
        'shift dr': ('shift dr', 'exit1 dr'), 'exit1 dr': ('pause dr', 'upd dr'),
        'pause dr': ('pause dr', 'exit2 dr'), 'exit2 dr': ('shift dr', 'upd dr'),
        'upd dr': ('idle', 'sel dr'),
        'sel ir': ('cap ir', 'reset'), 'cap ir': ('shift ir', 'exit1 ir'),
        'shift ir': ('shift ir', 'exit1 ir'), 'exit1 ir': ('pause ir', 'upd ir'),
        'pause ir': ('pause ir', 'exit2 ir'), 'exit2 ir': ('shift ir', 'upd ir'),
        'upd ir': ('idle', 'sel dr')}
IDCODE = 0x2BA01477


class Tap:
    """Four-bit IR, IDCODE (0b1110) and BYPASS. TDO moves on falling TCK."""

    def __init__(self, pads):
        self.pads, self.state, self.ir = pads, 'reset', 0b1110
        self.shift, self.length = 0, 1
        self.seen, self.tdo, self.faults, self.moved = [], [], [], 0
        pads.watch.append(self.saw)

    def saw(self, net, level):
        p = self.pads
        if net in ('tms', 'tdi'):
            if p.level['tck']:
                self.faults.append('%s moved while TCK was high' % net)
            self.moved = now_ps()
        elif net == 'tck' and level:
            if now_ps() - self.moved < 20_000:
                self.faults.append('setup of %d ps' % (now_ps() - self.moved))
            tms, tdi = p.level['tms'], p.level['tdi']
            self.seen.append((tms, tdi))
            self.tdo.append(p.level['tdo'])
            s = self.state
            if s.startswith('shift'):
                self.shift = self.shift >> 1 | tdi << (self.length - 1)
            elif s == 'cap dr':
                self.shift, self.length = (IDCODE, 32) if self.ir == 0b1110 else (0, 1)
            elif s == 'cap ir':
                self.shift, self.length = 0b0001, 4
            self.state = NEXT[s][tms]
        elif net == 'tck':
            if self.state == 'upd ir':
                self.ir = self.shift
            elif self.state == 'reset':
                self.ir = 0b1110
            out = self.shift & 1 if self.state.startswith('shift') else 1
            spawn(self.late(out))

    async def late(self, out):
        await Timer(20, 'ns')
        self.pads.set('tdo', 'tap', out)


async def setup(dut, div=0x100):
    spi = await reset(dut)
    pads = Pads(dut, {'tck': [TCK], 'tms': [TMS], 'tdi': [TDI], 'tdo': [TDO]})
    await spi.write(host.xbar_in_addr(E), [host.input_selects(
        [None, None, None, host.in_pin_uio(TDO)])])
    await load(spi, E, program('jtag/jtag.cham'), div, out_base=1, in_base=3,
               autopull=True, autopush=True, push_bits=16)
    await start(spi, E)
    spawn(pads.run())
    await Timer(2_000_000, 'ps')
    return spi, Tap(pads)


async def play(spi, tap, tms, tdi):
    words = host.jtag_words(tms, tdi)
    at = len(tap.seen)
    back = []
    for w in words:
        await push(spi, E, w)
        back.append(await wait_pop(spi, E))
    await Timer(2_000_000, 'ps')
    seen = tap.seen[at:]
    assert len(seen) == 16 * len(words), 'a word is not 16 clocks'
    assert seen[:len(tms)] == list(zip(tms, tdi)), 'TMS or TDI differ'
    got = host.jtag_tdo(back, 16 * len(words))
    assert got == tap.tdo[at:], ('TDO differs', got, tap.tdo[at:])
    assert not tap.faults, tap.faults[:5]
    return got[:len(tms)]


@cocotb.test(skip=GATES)
async def chip_indep_jtag_random(dut):
    """Random TMS and TDI, 1 to 100 clocks: every bit in place both ways."""
    rng = seeded(dut, 'jtag_random')
    for div in (0x100, 0x280):
        spi, tap = await setup(dut, div)
        for _ in range(cases(12)):
            n = rng.randrange(1, 101)
            p = rng.choice([0.15, 0.5])
            await play(spi, tap, [int(rng.random() < p) for _ in range(n)],
                       [rng.randrange(2) for _ in range(n)])


@cocotb.test(skip=GATES)
async def chip_indep_jtag_scan(dut):
    """IDCODE after reset, then BYPASS, with pauses in the middle of scans."""
    rng = seeded(dut, 'jtag_scan')
    spi, tap = await setup(dut)

    async def scan(ir, bits):
        """Shift bits through IR or DR from idle; returns the TDO bits."""
        tms = [1, 1, 0, 0] if ir else [1, 0, 0]
        tdi, take = [0] * len(tms), []
        for i, b in enumerate(bits):
            take.append(len(tms))
            tdi.append(b)
            last = i == len(bits) - 1
            pause = not last and rng.random() < 0.1
            tms.append(int(last or pause))
            if pause:
                n = rng.randrange(1, 4)
                tms += [0] * n + [1, 0]
                tdi += [0] * (n + 2)
        tms += [1, 0]
        tdi += [0, 0]
        got = await play(spi, tap, tms, tdi)
        assert tap.state == 'idle', tap.state
        return [got[k] for k in take]
    await play(spi, tap, [1] * 5 + [0], [1] * 6)
    for _ in range(cases(3)):
        got = await scan(False, [rng.randrange(2) for _ in range(32)])
        assert sum(b << k for k, b in enumerate(got)) == IDCODE, got
        assert await scan(True, [1, 1, 1, 1]) == [1, 0, 0, 0]
        data = [rng.randrange(2) for _ in range(20)]
        assert await scan(False, data) == [0] + data[:-1]
        assert await scan(True, [0, 1, 1, 1]) == [1, 0, 0, 0]
