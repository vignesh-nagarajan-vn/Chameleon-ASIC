# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/swd, written from the Arm Debug Interface
specification (ADIv5, chapter B4) and the README without seeing the firmware
or its first tests. docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, Pads, cases, host, levels, load, now_ps, pop, program, push, reset,
                   seeded, spawn, start, wait_pop)

E = 1
OK, WAIT, FAULT, NONE = 'ok', 'wait', 'fault', 'none'
ACK = {OK: [1, 0, 0], WAIT: [0, 1, 0], FAULT: [0, 0, 1]}


class Target:
    """An SW-DP. It samples SWDIO on rising SWCLK and drives it after rising
    SWCLK. It is deaf until a line reset, the JTAG-to-SWD word and another
    line reset."""

    def __init__(self, pads):
        self.pads = pads
        self.plan = []            # answers for the next requests
        self.bad_parity = False
        self.reads = []           # data to return
        self.log = []             # (APnDP, RnW, address, answer, written data)
        self.faults = []
        self.awake = False
        self.edges = 0
        self.changed = 0
        self.driving = False
        self.fsm = self.run()
        next(self.fsm)
        pads.watch.append(self.saw)

    def saw(self, net, level):
        if net == 'dio':
            self.changed = now_ps()
        elif level:
            self.edges += 1
            if self.edges > 1 and now_ps() - self.changed < 20_000:
                self.faults.append('SWDIO setup of %d ps' % (now_ps() - self.changed))
            if self.driving and self.pads.chip(1) is not None:
                self.faults.append('both sides drive SWDIO')
            out = self.fsm.send(self.pads.level['dio'])
            spawn(self.apply(out))

    async def apply(self, out):
        await Timer(20, 'ns')
        if out is not None and self.pads.chip(1) is not None:
            self.faults.append('no turnaround before the target drives')
        self.driving = out is not None
        self.pads.set('dio', 'target', 1 if out is None else out)

    def wake(self):
        """Bits until the switch sequence is complete."""
        seen = ''
        select = ''.join(str(0xE79E >> k & 1) for k in range(16))
        while True:
            seen = (seen + str((yield)))[-200:]
            if seen.endswith('00') and select in seen:
                before, after = seen.rsplit(select, 1)
                if before.endswith('1' * 50) and after.startswith('1' * 50) and \
                        set(after[50:]) <= {'0', '1'} and '10' in after:
                    self.awake = True
                    return

    def run(self):
        yield from self.wake()
        while True:
            bit = yield
            if not bit:
                continue                                  # idle
            req = []
            for _ in range(7):
                req.append((yield))
            if req == [1] * 7:                            # a line reset
                yield from self.wake()
                continue
            ap, rnw, a2, a3, parity, stop, park = req
            if (ap + rnw + a2 + a3 + parity) % 2 or stop or not park:
                self.faults.append('bad request %s' % req)
                continue
            kind = self.plan.pop(0) if self.plan else OK
            addr = a2 << 2 | a3 << 3
            if kind == NONE:
                self.log.append((ap, rnw, addr, kind, None))
                yield from self.wake()                    # deaf until a line reset
                continue
            out = ACK[kind]
            yield None                                    # turnaround
            for b in out:
                yield b
            if kind == OK and rnw:
                value = self.reads.pop(0)
                stream = [value >> k & 1 for k in range(32)]
                stream.append(sum(stream) % 2 ^ self.bad_parity)
                for b in stream:
                    yield b
                yield None                                # turnaround
                self.log.append((ap, rnw, addr, kind, None))
            else:
                yield None                                # turnaround
                if kind == OK:
                    data = []
                    for _ in range(33):
                        data.append((yield))
                    if sum(data) % 2:
                        self.faults.append('write parity')
                    self.log.append((ap, rnw, addr, kind,
                                     sum(b << k for k, b in enumerate(data[:32]))))
                else:
                    self.log.append((ap, rnw, addr, kind, None))


async def setup(dut, div=0x100):
    spi = await reset(dut)
    pads = Pads(dut, {'clk': [0], 'dio': [1]})
    await spi.write(host.xbar_in_addr(E), [host.input_selects([None, host.in_pin_uio(1)])])
    await load(spi, E, program('swd/swd.cham'), div, out_base=1, in_base=1,
               in_right=False)
    await start(spi, E)
    spawn(pads.run())
    target = Target(pads)
    await Timer(2_000_000, 'ps')
    return spi, target


async def wake(spi):
    for w in host.swd_line_reset():
        await push(spi, E, w)


async def request(spi, t, ap, rnw, addr, data, kind, bad=False):
    """One transfer; returns the RX words."""
    t.plan.append(kind)
    t.bad_parity = bad
    if rnw and kind == OK:
        t.reads.append(data)
    await push(spi, E, host.swd_request(ap, rnw, addr))
    if not rnw:
        await push(spi, E, data)
    out = [await wait_pop(spi, E)]
    if rnw and kind == OK:
        out.append(await wait_pop(spi, E))
    await Timer(3_000_000, 'ps')
    assert not await pop(spi, E), 'an extra RX word'
    return out


@cocotb.test(skip=GATES)
async def chip_indep_swd_random(dut):
    """Random DP and AP reads and writes answered with OK, WAIT, FAULT or a
    wrong parity bit, at two clock rates."""
    rng = seeded(dut, 'swd_random')
    n = cases(40)
    for div in (0x100, 0x340):
        spi, t = await setup(dut, div)
        await wake(spi)
        for k in range(n):
            ap, rnw, addr = rng.randrange(2), rng.randrange(2), 4 * rng.randrange(4)
            data = rng.choice([rng.getrandbits(32), 0, 0xFFFFFFFF, 1, 0x80000000])
            kind = rng.choice([OK, OK, OK, WAIT, FAULT])
            bad = bool(rnw) and kind == OK and rng.random() < 0.25
            got = await request(spi, t, ap, rnw, addr, data, kind, bad)
            note = '%d: %s' % (k, (ap, rnw, addr, hex(data), kind, bad))
            assert t.awake, 'the switch sequence is wrong'
            status = {OK: 4, WAIT: 2, FAULT: 1}[kind] | 8 * bad
            assert got == ([data] if rnw and kind == OK else []) + [status], (note, got)
            assert t.log[-1] == (ap, rnw, addr, kind, None if rnw or kind != OK else data), \
                (note, t.log[-1])
            assert len(t.log) == k + 1 and not t.faults, (note, t.faults)
        edges = t.edges
        await Timer(20_000_000, 'ps')
        dut._log.info('DIV %#x: %d transfers; %d clocks while idle', div, n, t.edges - edges)


@cocotb.test(skip=GATES)
async def chip_indep_swd_no_target(dut):
    """Nobody answers (SWDIO stays high): the status shows no valid ACK, a
    write does not leave its data word behind, and a line reset recovers."""
    rng = seeded(dut, 'swd_no_target')
    spi, t = await setup(dut)
    await wake(spi)
    for k in range(cases(4)):
        for rnw in (1, 0):
            got = await request(spi, t, 0, rnw, 4, rng.getrandbits(32), NONE)
            dut._log.info('%s without an answer: %s', 'read' if rnw else 'write', got)
            while (await levels(spi, E))[0]:
                pass
            extra = await pop(spi, E)
            assert got[-1] & 7 not in (1, 2, 4), (got, extra)
            await wake(spi)
            await Timer(60_000_000, 'ps')
            value = rng.getrandbits(32)
            assert await request(spi, t, 0, 1, 0, value, OK) == [value, 4]
            assert not t.faults, t.faults
