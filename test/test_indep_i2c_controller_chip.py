# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/i2c_controller, written from the I2C-bus
specification (UM10204) and the README without seeing the firmware or its
first tests. docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, Pads, cases, host, load, now_ps, program, push, reset, seeded, spawn,
                   start, wait_pop)

E = 1


class Target:
    """A bus monitor that is also a target at one address. It reacts to
    edges only, and checks the fast-mode timing of the controller."""

    def __init__(self, pads, rng, address):
        self.pads, self.rng, self.address = pads, rng, address
        self.log = []                   # 'S', 'P', ('byte', value, acked)
        self.faults = []
        self.replies = []               # bytes to send
        self.nack = set()               # numbers of written data bytes to refuse
        self.stretch = 0                # longest stretch in us
        self.count, self.value, self.mode = None, 0, 'idle'
        self.t = {'scl0': 0, 'scl1': 0, 'sda': 0, 'S': 0, 'P': 0}
        pads.watch.append(self.saw)

    def need(self, name, since, ns):
        if now_ps() - self.t[since] < ns * 1000 - 100:
            self.faults.append('%s is %d ns, at least %d needed' % (
                name, (now_ps() - self.t[since]) // 1000, ns))

    def saw(self, net, level):
        if net == 'sda':
            if self.pads.level['scl']:
                if level == 0:
                    if self.log and self.log[-1] == 'P':
                        self.need('tBUF', 'P', 1300)
                    else:
                        self.need('tSU;STA', 'scl1', 600)
                    self.event('S')
                    self.count, self.value, self.mode, self.first = 0, 0, 'listen', True
                    self.number = 0
                else:
                    self.need('tSU;STO', 'scl1', 600)
                    self.event('P')
                    self.mode = 'idle'
                    self.out(1)
            self.t['sda'] = now_ps()
        elif level:
            self.need('tLOW', 'scl0', 1300)
            self.need('tSU;DAT', 'sda', 100)
            self.t['scl1'] = now_ps()
            self.rise()
        else:
            self.need('tHD;STA' if self.log and self.log[-1] == 'S' and self.count == 0
                      else 'tHIGH', 'S' if self.count == 0 and self.log[-1] == 'S' else 'scl1', 600)
            self.t['scl0'] = now_ps()
            spawn(self.fall())

    def event(self, what):
        self.t[what] = now_ps()
        if self.count not in (None, 0, 1):
            self.faults.append('%s after %d bits' % (what, self.count))
        self.log.append(what)

    def out(self, v):
        self.pads.set('sda', 'target', v)

    def rise(self):
        if self.count is None:
            return
        self.count += 1
        bit = self.pads.level['sda']
        if self.count <= 8:
            self.value = self.value << 1 | bit
        else:
            self.log.append(('byte', self.value, bit == 0))

    async def fall(self):
        if self.count is None:
            return
        if self.stretch and self.rng.random() < 0.2:
            self.pads.set('scl', 'target', 0)
            await Timer(self.rng.randrange(100, 1000 * self.stretch), 'ns')
        else:
            await Timer(300, 'ns')                    # data valid after SCL falls
        if self.count == 8:
            self.out(1)
            if self.mode == 'listen' and self.first:
                self.mode = ('send' if self.value & 1 else 'take') \
                    if self.value >> 1 == self.address else 'other'
                self.out(self.mode == 'other')
            elif self.mode == 'take':
                self.out(self.number in self.nack)
                self.number += 1
            self.first = False
        elif self.count == 9 or self.count == 0:
            if self.count == 9 and self.mode == 'send' and self.log[-1][2] is False:
                self.mode = 'other'                   # the controller refused more
            self.count, self.value = 0, 0
            self.out(1)
            self.byte = 0xFF
            if self.mode == 'send':
                self.byte = self.replies.pop(0) if self.replies else 0xFF
                self.out(self.byte >> 7)
        elif self.mode == 'send' and not self.first:
            self.out(self.byte >> (7 - self.count) & 1)
        if self.pads.pull['scl'].get('target'):
            await Timer(300, 'ns')                    # data setup before SCL rises
            self.pads.set('scl', 'target', 1)


async def setup(dut, rng, name, div, **cfg):
    spi = await reset(dut)
    pads = Pads(dut, {'scl': [0], 'sda': [1]})
    await spi.write(host.xbar_in_addr(E), [host.input_selects(
        [host.in_pin_uio(0), host.in_pin_uio(1)])])
    await load(spi, E, program('i2c_controller/' + name), div, out_base=1, in_base=1,
               out_right=False, pull_bits=16, **cfg)
    await start(spi, E)
    spawn(pads.run())
    t = Target(pads, rng, rng.randrange(8, 0x78))
    await Timer(5_000_000, 'ps')
    assert pads.level == {'scl': 1, 'sda': 1}
    return spi, t


@cocotb.test(skip=GATES)
async def chip_indep_i2c_transfer(dut):
    """i2c_transfer: random transfers of several messages, with stretched
    clocks, refused bytes and an absent target."""
    rng = seeded(dut, 'i2c_transfer')
    spi, t = await setup(dut, rng, 'i2c_transfer.cham', 0x1000, in_right=False)
    n = cases(6)
    for k in range(n):
        t.log.clear()
        t.stretch = rng.choice([0, 0, 20])
        words, bus, results = [], [], []
        for _ in range(rng.randrange(1, 4)):                 # messages
            here = rng.random() < 0.85
            read = rng.randrange(2)
            size = rng.randrange(0 if not read else 1, 4)
            address = (t.address if here else t.address ^ 1) << 1 | read
            words.append(host.i2c_transfer_write(address, start=True))
            bus += ['S', ('byte', address, here)]
            results.append((address, here))
            t.nack = set()
            for i in range(size):
                if read:
                    b = rng.choice([rng.randrange(256), 0, 0xFF]) if here else 0xFF
                    if here:
                        t.replies.append(b)
                    ack = i < size - 1
                    words.append(host.i2c_transfer_read(ack))
                    results.append((b, ack))
                    bus.append(('byte', b, ack))
                else:
                    b = rng.randrange(256)
                    words.append(host.i2c_transfer_write(b))
                    results.append((b, here))
                    bus.append(('byte', b, here))
        words[-1] |= 1 << 5                                  # STOP
        bus.append('P')
        got = []
        for w in words:
            await push(spi, E, w)
            got.append(host.i2c_transfer_result(await wait_pop(spi, E)))
        await Timer(60_000_000, 'ps')
        assert t.log == bus, '%d: bus %s, expected %s' % (k, t.log, bus)
        assert got == results, '%d: host %s, expected %s' % (k, got, results)
        assert not t.faults, t.faults[:5]
        assert t.pads.level == {'scl': 1, 'sda': 1} and not t.replies
    dut._log.info('%d transfers', n)


@cocotb.test(skip=GATES)
async def chip_indep_i2c_controller(dut):
    """i2c_controller: two-byte writes, with refused bytes."""
    rng = seeded(dut, 'i2c_controller')
    spi, t = await setup(dut, rng, 'i2c_controller.cham', 0x1000, in_right=True, autopush=True)
    for k in range(cases(6)):
        t.log.clear()
        t.stretch = rng.choice([0, 20])
        here, data = rng.random() < 0.8, rng.randrange(256)
        t.nack = {0} if rng.random() < 0.3 else set()
        address = (t.address if here else t.address ^ 1) << 1
        await push(spi, E, ~(address << 8 | data) & 0xFFFF)
        got = await wait_pop(spi, E)
        await Timer(60_000_000, 'ps')
        ok = here and not t.nack
        assert t.log == ['S', ('byte', address, here), ('byte', data, ok), 'P'], (k, t.log)
        assert got & 3 == (not here) | (not ok) << 1, (k, hex(got), here, ok)
        assert not t.faults, t.faults[:5]
