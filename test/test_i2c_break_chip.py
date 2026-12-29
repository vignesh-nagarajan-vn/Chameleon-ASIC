"""Breakpoints on a live I2C bus (programs/i2c_break) through the chip pins.

The chip sits between a controller and a target, both written from the I2C
specification (i2c_bus.py). Each bus has its own pull-ups and its own sigrok
decoder, so every claim about what a side saw comes from that side's wires.
"""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, with_timeout

from test import reset, ROOT, oracle, CLOCK_HZ, IRQ
from i2c_bus import Controller, Target
from chameleon import asm, host, wirebreak

E = 1
PROGRAM = os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham')
DEV = 0x48


class Bench:
    """uio[0] and uio[1] are the upstream SCL and SDA, uio[2] and uio[3] the
    downstream ones."""

    def __init__(self, dut, spi, program):
        self.dut, self.spi, self.program = dut, spi, program
        self.up, self.down = [], []
        self.controller = None
        self.target = Target(DEV, [(7 * k + 21) & 0xFF for k in range(256)])
        self.events = []

    async def bus(self):
        dut = self.dut
        up_pull = down_pull = (False, False)
        while True:
            await FallingEdge(dut.clk)
            oe = int(dut.uio_oe.value)
            assert not int(dut.uio_out.value) & oe & 15, 'a line was driven high'
            lines = [int(not (p or oe >> k & 1)) for k, p in enumerate(up_pull + down_pull)]
            dut.uio_in.value = sum(v << k for k, v in enumerate(lines))
            self.up.append(lines[0] | lines[1] << 1)
            self.down.append(lines[2] | lines[3] << 1)
            if self.controller:
                up_pull = self.controller.step(tuple(lines[:2]))
            down_pull = self.target.step(tuple(lines[2:]))

    async def poke(self, label, word):
        await self.spi.write(self.program.labels[label], [word])

    async def peek(self, label):
        return (await self.spi.read(self.program.labels[label]))[0]

    async def arm(self, base, words):
        for addr, part in wirebreak.writes(base, words):
            await self.spi.write(addr, part)

    def frozen(self):
        return int(self.dut.uo_out.value) >> IRQ & 1

    async def resume(self):
        await self.spi.write(host.engine_addr(E, host.CONTROL), [host.CTRL_STICKY_CLEAR])
        await self.spi.write(host.global_addr(host.G_FLAGS_SET), [wirebreak.RESUME_FLAG])

    async def run(self, ops, on_hit=None, half=80):
        """Play `ops`; call `on_hit` each time the bus freezes."""
        self.up.clear(), self.down.clear()
        self.controller = ctrl = Controller(ops, half=half)
        stops = 0
        while not ctrl.done:
            await ClockCycles(self.dut.clk, 20)
            if self.frozen():
                assert on_hit, 'stopped without a breakpoint'
                stops += 1
                await on_hit(self)
                await self.resume()
        await ClockCycles(self.dut.clk, 1200)
        assert self.up[-1] == self.down[-1] == 3, 'both buses idle at the end'
        return ctrl.log, stops

    def decoded(self, samples):
        out = oracle.decode('i2c', samples, CLOCK_HZ, {'scl': 0, 'sda': 1})
        return [tuple(p[:2]) if p[0].startswith(('ADDR', 'DATA')) else p[0]
                for _, _, p in out if p[0] not in ('BITS', 'BIT')]


async def bench(dut):
    spi = await reset(dut)
    dut.uio_in.value = 15
    program = asm.assemble_file(PROGRAM)[0]
    await spi.write(program.base, program.words)
    b = Bench(dut, spi, program)
    await b.poke('halfbit', 20)
    for k in range(4):
        src = host.src_engine(E, k)
        await spi.write(host.xbar_bidir_addr(k), [host.route(src, oe_src=src)])
    await spi.write(host.xbar_in_addr(E),
                    [host.input_selects([host.in_pin_uio(k) for k in range(4)])])
    await spi.write(host.engine_addr(E, host.CFG0), host.cfg_words(
        program.config(), 0x100, in_base=1, in_right=False, out_base=3, out_right=False))
    await spi.write(host.global_addr(host.G_IRQ_MASK), [1 << E])
    cocotb.start_soon(b.bus())
    await spi.write(host.engine_addr(E, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 100)
    return b


def write(reg, *data, dev=DEV):
    return [('start',), ('write', dev << 1), ('write', reg)] + \
        [('write', d) for d in data] + [('stop',)]


def read(reg, n, dev=DEV):
    return [('start',), ('write', dev << 1), ('write', reg), ('start',),
            ('write', dev << 1 | 1)] + [('read', k < n - 1) for k in range(n)] + [('stop',)]


@cocotb.test()
async def chip_i2c_break_transparent(dut):
    """With no breakpoint, a write, a read with a repeated START, a missing
    device and a bare address pass through, and both buses decode the same."""
    b = await bench(dut)
    ops = write(0x10, 0xA5, 0x00, 0xFF) + read(0x10, 3) + write(0x10, 0x77, dev=0x22) + \
        [('start',), ('write', DEV << 1), ('stop',)] + read(0x80, 1)
    log, stops = await with_timeout(cocotb.start_soon(b.run(ops)), 5, 'ms')
    assert not stops
    assert b.target.regs[0x10:0x13] == [0xA5, 0x00, 0xFF]
    assert [v[1] for v in log if v[0] == 'read'] == [0xA5, 0x00, 0xFF, (7 * 0x80 + 21) & 0xFF]
    assert [v[2] for v in log if v[0] == 'write'] == [True] * 8 + [False] * 3 + [True] * 4
    if oracle is not None:
        up, down = b.decoded(b.up), b.decoded(b.down)
        assert up == down, (up, down)
        assert up.count('START REPEAT') == 2 and up.count('STOP') == 5


@cocotb.test()
async def chip_i2c_break_edit_read(dut):
    """The sensor says 21; the bus freezes on that byte, the host changes it
    to 91, and the controller reads 91. The bytes around it are untouched."""
    b = await bench(dut)
    b.target.regs[0:3] = [21, 0x40, 0x99]
    await b.arm(*wirebreak.breakpoint(b.program, 0, DEV, 0, True))

    async def edit(b):
        assert wirebreak.event((await b.peek('key') & 0xFFFF) << 16) == (DEV, True, 0, 0, 0)
        assert await b.peek('byte') == 21
        seen = len(b.up)
        await ClockCycles(dut.clk, 12_000)     # 200 us, 20 bit times at 100 kHz
        assert not any(s & 1 for s in b.up[seen:]), 'SCL is held low'
        assert not any(s & 1 for s in b.down[seen:])
        await b.poke('byte', 91)

    log, stops = await with_timeout(cocotb.start_soon(
        b.run(read(0, 2) + read(1, 1), edit)), 10, 'ms')
    assert stops == 1
    assert [v[1] for v in log if v[0] == 'read'] == [91, 0x40, 0x40]
    assert b.target.regs[0:3] == [21, 0x40, 0x99]
    if oracle is not None:
        up, down = b.decoded(b.up), b.decoded(b.down)
        assert ('DATA READ', 91) in up and ('DATA READ', 21) not in up
        assert ('DATA READ', 21) in down and ('DATA READ', 91) not in down


@cocotb.test()
async def chip_i2c_break_edit_write(dut):
    """A write is stopped before the device sees the byte, and changed. A
    linear breakpoint finds the register in the middle of a longer write."""
    b = await bench(dut)
    before = list(b.target.regs)
    await b.arm(*wirebreak.breakpoint(b.program, 2, DEV, 0x32, False, linear=True))

    async def edit(b):
        assert await b.peek('byte') == 0x13
        assert b.target.regs[0x32] == before[0x32], 'the device has not seen it'
        await b.poke('byte', 0xEE)

    log, stops = await with_timeout(cocotb.start_soon(
        b.run(write(0x30, 0x11, 0x12, 0x13, 0x14) + write(0x20, 0x13), edit)), 5, 'ms')
    assert stops == 1 and all(v[2] for v in log)
    assert b.target.regs[0x30:0x34] == [0x11, 0x12, 0xEE, 0x14]
    assert b.target.regs[0x20] == 0x13


@cocotb.test()
async def chip_i2c_break_step_and_remove(dut):
    """Stop on every byte, then remove the breakpoint while the bus is
    frozen: the rest of the transfer runs."""
    b = await bench(dut)
    b.target.stretch = 700                     # a slow device
    await b.arm(*wirebreak.every_byte(b.program, 1))
    seen = []

    async def step(b):
        seen.append(await b.peek('byte'))
        if len(seen) == 3:
            await b.arm(*wirebreak.empty(b.program, 1))

    want = [(7 * k + 21) & 0xFF for k in range(5, 10)]
    log, stops = await with_timeout(cocotb.start_soon(b.run(read(5, 5), step)), 5, 'ms')
    assert stops == 3 and seen == want[:3]
    assert [v[1] for v in log if v[0] == 'read'] == want
    level = (await b.spi.read(host.engine_addr(E, host.FIFO_STATUS)))[0] >> 2 & 3
    got = await b.spi.read(host.engine_addr(E, host.RX_FIFO), level)
    assert [wirebreak.event(w) for w in got] == \
        [(DEV, True, 5, k, want[k]) for k in range(level)] and level == 2


@cocotb.test()
async def chip_i2c_break_full_trace(dut):
    """The trace that waits for the host, with a host that looks once in
    many bytes. No byte is missing, and each comes with the register that the
    device was at, also for a read that sends no pointer. The control run with
    the ordinary trace loses bytes and says so."""
    rng = random.Random(int(os.environ.get('BLIND_SEED', '1')) + 40)
    b = await bench(dut)
    p = b.program
    for full in (False, True):
        if full:
            for addr, part in wirebreak.full_trace(p, p.base + len(p.words)):
                await b.spi.write(addr, part)
        ops, want, pointer, sent = [], [], b.target.pointer, None
        for k in range(6):
            n, reading = rng.randrange(1, 4), k % 3 > 0
            if k % 3 == 2:                      # no register: the device goes on
                ops += [('start',), *read(0, n)[4:]]
            else:
                sent = pointer = rng.choice([0x40, 0xFE])
                ops += read(pointer, n) if reading else write(pointer, *[k + 1] * n)
            for i in range(n):
                want.append((DEV, reading, sent, i, pointer))
                pointer = pointer + 1 & 0xFF
        words, over = [], []

        async def slow_host():
            while len(over) < 2:                # once more after the last byte
                over.extend(over)
                await ClockCycles(dut.clk, 15000)
                while level := (await b.spi.read(
                        host.engine_addr(E, host.FIFO_STATUS)))[0] >> 2 & 3:
                    words.extend(await b.spi.read(host.engine_addr(E, host.RX_FIFO), level))

        reader = cocotb.start_soon(slow_host())
        await with_timeout(cocotb.start_soon(b.run(ops)), 20, 'ms')
        over.append(True)
        await reader
        lost = (await b.spi.read(host.global_addr(host.G_IRQ_STATUS)))[0] >> 8 + E & 1
        if full:
            got = [wirebreak.full_event(*pair) for pair in zip(words[::2], words[1::2])]
            assert [(*e[:4], e[5]) for e in got] == want and len(words) == 2 * len(want) and not lost
        else:
            assert len(words) < len(want) and lost
            await b.spi.write(host.engine_addr(E, host.CONTROL), [host.CTRL_STICKY_CLEAR])


@cocotb.test()
async def chip_i2c_break_no_pointer(dut):
    """A read of a device that got no pointer of its own, after a pointer to
    another one. The program does not know the register, so no breakpoint may
    stop there, whatever the other pointer was, and the full trace says so."""
    b = await bench(dut)
    p = b.program
    for addr, part in wirebreak.full_trace(p, p.base + len(p.words)):
        await b.spi.write(addr, part)
    own = DEV << 1 | 1
    # The pointer that went to device 0x22 is the address byte of this read.
    await b.arm(*wirebreak.breakpoint(p, 0, DEV, 0, True))
    await b.arm(*wirebreak.breakpoint(p, 1, DEV, 0, True, linear=True))
    await b.arm(*wirebreak.breakpoint(p, 2, DEV, own, True))
    await b.arm(*wirebreak.breakpoint(p, 3, DEV, own, True, linear=True))
    words = []

    async def reader():
        while True:
            await ClockCycles(dut.clk, 500)
            if (await b.spi.read(host.engine_addr(E, host.FIFO_STATUS)))[0] >> 2 & 3:
                words.extend(await b.spi.read(host.engine_addr(E, host.RX_FIFO)))

    task = cocotb.start_soon(reader())
    stops = 0
    for dev, ops in ((0x22, [('start',), ('write', 0x22 << 1), ('write', own), ('stop',)]),
                     (DEV, [('start',), *read(0, 2)[4:]])):
        b.target.address = dev                  # one model plays both devices
        log, more = await with_timeout(cocotb.start_soon(b.run(ops)), 5, 'ms')
        assert all(v[2] for v in log if v[0] == 'write'), 'the device answers'
        stops += more
    await ClockCycles(dut.clk, 3000)
    task.cancel()
    assert not stops, f'{stops} stops at a register the device was not at'
    got = [wirebreak.full_event(*words[k:k + 2]) for k in (0, 2)]
    assert len(words) == 4 and [(e[0], e[1], e[3], e[5]) for e in got] == \
        [(DEV, True, 0, None), (DEV, True, 1, None)], got


class Several:
    """Devices on one bus: the lines are low if any of them pulls."""

    def __init__(self, *devices):
        self.devices = {d.address: d for d in devices}

    def step(self, lines):
        return tuple(any(pull) for pull in zip(*[d.step(lines) for d in self.devices.values()]))


@cocotb.test()
async def chip_i2c_break_positions(dut):
    """Three devices, and transfers between them in random order, most of them without a pointer. With
    `wirebreak.positions` the program knows the register of each byte, for the breakpoints
    and for the trace. The control run without it misses stops and registers."""
    rng = random.Random(int(os.environ.get('BLIND_SEED', '1')) + 60)
    b = await bench(dut)
    p = b.program
    end = p.base + len(p.words)
    for addr, part in wirebreak.full_trace(p, end):
        await b.spi.write(addr, part)
    silent = 0x31                               # it never gets a pointer
    everyone = [DEV, 0x50, 0x7F, silent]
    at, first, ops, want, hard = dict.fromkeys(everyone), dict.fromkeys(everyone), [], [], set()
    last = None                                 # the device of the last pointer
    for k, dev in enumerate(everyone + [rng.choice(everyone[:3]) for _ in range(6)]):
        n = rng.randrange(1, 4)
        kind = 'here' if dev == silent else 'read' if k < 3 else rng.choice(['here', 'here', 'here', 'read', 'write'])
        if kind == 'here':
            ops += [('start',), *read(0, n, dev)[4:]]
        else:
            at[dev], last = rng.choice([0x40, 0xFE]), dev
            first[dev] = at[dev]
            ops += read(at[dev], n, dev) if kind == 'read' else write(at[dev], *[k] * n, dev=dev)
        for i in range(n):
            want.append((dev, kind != 'write', first[dev], i, at[dev]))
            if at[dev] is not None:
                if dev != last:
                    hard.add((dev, at[dev]))    # one pointer for the whole bus is not enough here
                at[dev] = at[dev] + 1 & 0xFF
    watched = rng.sample(sorted(hard), min(len(hard), wirebreak.SLOTS))
    due = [(e[0], e[4]) for e in want if e[1] and (e[0], e[4]) in watched]
    for k, (dev, reg) in enumerate(watched):
        await b.arm(*wirebreak.breakpoint(p, k, dev, reg, True, linear=True))
    for known in (False, True):
        if known:
            for addr, part in wirebreak.positions(p, end + 6):
                await b.spi.write(addr, part)
        b.target = Several(*[Target(d, [(5 * k + d) & 0xFF for k in range(256)]) for d in everyone])
        words, seen = [], []

        async def on_hit(b):
            pos = await b.peek('pos')
            seen.append((pos >> 9 & 0x7F, wirebreak.position(pos)))

        # The host has one SPI port, so the trace is read between the looks at the interrupt
        b.up.clear(), b.down.clear()
        b.controller = ctrl = Controller(ops, half=40)
        quiet = 0
        while quiet < 25:
            await ClockCycles(dut.clk, 60)
            if b.frozen():
                await on_hit(b)
                await b.resume()
            while (await b.spi.read(host.engine_addr(E, host.FIFO_STATUS)))[0] >> 2 & 3:
                words.extend(await b.spi.read(host.engine_addr(E, host.RX_FIFO)))
            quiet += ctrl.done
        got = [wirebreak.full_event(*pair) for pair in zip(words[::2], words[1::2])]
        got = [(e[0], e[1], e[2] if e[5] is not None else None, e[3], e[5]) for e in got]
        assert [e[:2] + e[3:4] for e in got] == [e[:2] + e[3:4] for e in want]
        if known:
            assert got == want, [pair for pair in zip(got, want) if pair[0] != pair[1]]
            assert seen == due, (seen, due)
        else:
            assert sum(e[4] is None for e in got) > sum(e[4] is None for e in want)
            assert len(seen) < len(due), (seen, due)


class Quitter(Controller):
    """A controller with one more op: ('bits', n) reads n bits of a byte. The
    START or STOP after it comes in the middle of the byte."""

    def _run(self, ops):
        for op in ops:
            if op[0] == 'bits':
                for _ in range(op[1]):
                    yield from self._clock(False)
            else:
                yield from super()._run([op])


@cocotb.test()
async def chip_i2c_break_cut_read(dut):
    """A read that ends before its first byte does: the SMBus quick read, which
    is an address and a STOP, and a controller that gives up after some bits.
    The next transfer, right behind it, works as on a direct bus, and a
    breakpoint in it stops."""
    rng = random.Random(int(os.environ.get('BLIND_SEED', '1')) + 80)
    first = [('start',), ('write', DEV << 1), ('write', 0x60), ('start',),
             ('write', DEV << 1 | 1)]
    await cut(dut, rng, [(f'{n} bits', first + [('bits', n)], end) for n, end in (
        (0, 'stop'), (rng.randrange(1, 8), 'stop'), (rng.randrange(1, 8), 'start'), (0, 'start'),
        (8, 'stop'), (8, 'start'))])            # in the place of its own ACK


@cocotb.test()
async def chip_i2c_break_cut_ack(dut):
    """The STOP or START comes in the ninth clock of a byte that no device
    acknowledges: an address or data after it. With SDA high the nine clocks of
    a bus clear (UM10204, 3.1.16) are such bytes, wherever they begin."""
    rng = random.Random(int(os.environ.get('BLIND_SEED', '1')) + 90)
    nobody = [('start',), ('write', 0x62)]
    clear = [('start',), ('write', DEV << 1), ('write', 0x60), ('start',),
             ('write', DEV << 1 | 1), ('bits', 8 + 9)]      # after 8 bits of a read
    await cut(dut, rng, [('address', [('start',), ('bits', 8)], 'stop'),
                         ('address', [('start',), ('bits', 8)], 'start'),
                         ('data', nobody + [('bits', 8)], 'stop'),
                         ('data', nobody + [('bits', 8)], 'start'),
                         ('bus clear', clear, 'stop'),
                         ('nine clocks', [('start',), ('bits', 9)], 'stop')])


async def cut(dut, rng, cases):
    """Each case is a name, a transfer that ends too soon, and its end."""
    b = await bench(dut)
    b.target.regs[0x60:0x70] = [0xFF] * 16      # a 0 would hold SDA, as on any bus
    await b.arm(*wirebreak.breakpoint(b.program, 0, DEV, 0x21, True, linear=True))
    rng.shuffle(cases)
    for k, (name, ops, end) in enumerate(cases):
        value, half = rng.randrange(256), rng.choice([40, 80, 150])
        b.target.stretch = rng.choice([0, 700])
        ops = ops + ([('stop',)] if end == 'stop' else [])
        ops += write(0x20 + k % 2, value, value ^ 0xFF)
        ops += read(0x20 + k % 2, 2)

        async def edit(b):
            assert await b.peek('pos') == (DEV << 1 | 1) << 8 | 0x21
            await b.poke('byte', 0x5A)

        b.controller, b.up[:], b.down[:] = Quitter(ops, half=half), [], []
        ctrl, stops = b.controller, 0

        async def play():
            nonlocal stops
            while not ctrl.done:
                await ClockCycles(dut.clk, 20)
                if b.frozen():
                    stops += 1
                    await edit(b)
                    await b.resume()
            await ClockCycles(dut.clk, 2500)

        case = f'{name}, then {end}, half {half}, stretch {b.target.stretch}'
        await with_timeout(cocotb.start_soon(play()), 5, 'ms')
        want = [value, value ^ 0xFF]
        assert b.target.regs[0x20 + k % 2:0x22 + k % 2] == want, case
        want[1 - k % 2] = 0x5A
        assert [v[1] for v in ctrl.log if v[0] == 'read'] == want and stops == 1, case
        assert all(v[2] for v in ctrl.log[-9:] if v[0] == 'write'), case
        assert b.up[-1] == b.down[-1] == 3, case


@cocotb.test()
async def chip_i2c_break_random(dut):
    """Random transfers with random breakpoints, stretching and bus speeds. A
    predictor written from the README says where the bus must stop, with which
    byte, and what each side must end up with. BLIND_SEED picks another run."""
    rng = random.Random(int(os.environ.get('BLIND_SEED', '1')) * 1000 + 17)
    b = await bench(dut)
    regs, pointer, last = list(b.target.regs), 0, 0
    slots = [None] * wirebreak.SLOTS
    total = 0
    for _ in range(9):
        # Arm one slot at random, with registers the transfers will reach.
        k = rng.randrange(4)
        reg, index, is_read = rng.randrange(0x40, 0x48), rng.randrange(3), rng.random() < .5
        slots[k] = rng.choice([None, ('one', reg, index, is_read), ('linear', reg, 0, is_read),
                               ('linear', reg, 0, is_read), ('every', 0, 0, False)])
        if slots[k] is None:
            await b.arm(*wirebreak.empty(b.program, k))
        elif slots[k][0] == 'every':
            await b.arm(*wirebreak.every_byte(b.program, k))
        else:
            await b.arm(*wirebreak.breakpoint(b.program, k, DEV, reg, is_read, index,
                                              linear=slots[k][0] == 'linear'))

        def stops_at(device, reading, index):
            for s in slots:
                if s and (s[0] == 'every' or device == DEV and s[3] == reading and (
                        (last, index) == s[1:3] if s[0] == 'one' else pointer == s[1])):
                    return True
            return False

        ops, want_log, want_stops = [], [], []

        def passing(device, reading, index, value):
            """A byte goes by: the host may change it at a stop."""
            if not stops_at(device, reading, index):
                return value
            new = rng.choice([value, rng.randrange(256)])
            want_stops.append((device, reading, last, index, value, new))
            return new

        for _ in range(rng.randrange(1, 3)):
            kind = rng.choice(['write', 'write', 'read', 'read', 'here', 'nobody'])
            reg, n = rng.randrange(0x3E, 0x48), rng.randrange(1, 5)
            if kind == 'write':
                data = [rng.randrange(256) for _ in range(n)]
                ops += write(reg, *data)
                last = pointer = reg
                want_log += [('write', v, True) for v in (DEV << 1, reg, *data)]
                for i, v in enumerate(data):
                    regs[pointer] = passing(DEV, False, i, v)
                    pointer = pointer + 1 & 0xFF
            elif kind == 'nobody':
                data = [rng.randrange(256) for _ in range(n)]
                ops += write(data[0], *data[1:], dev=0x22)
                want_log += [('write', v, False) for v in (0x44, *data)]
                for i, v in enumerate(data):
                    passing(0x22, False, i, v)
            else:
                if kind == 'read':
                    ops += read(reg, n)
                    last = pointer = reg
                    want_log += [('write', DEV << 1, True), ('write', reg, True)]
                else:                          # no register: the device goes on
                    ops += [('start',), *read(0, n)[4:]]
                want_log.append(('write', DEV << 1 | 1, True))
                for i in range(n):
                    want_log.append(('read', passing(DEV, True, i, regs[pointer])))
                    pointer = pointer + 1 & 0xFF
        b.target.stretch = rng.choice([0, 0, 300, 900])
        todo = list(want_stops)

        async def on_hit(b):
            assert todo, 'a stop too many'
            device, reading, reg, index, value, new = todo.pop(0)
            key = await b.peek('key')
            assert (key >> 9 & 0x7F, bool(key >> 8 & 1), key & 0xFF, key >> 16) == \
                (device, reading, reg, index), hex(key)
            assert await b.peek('byte') == value
            await ClockCycles(dut.clk, rng.randrange(400))
            if new != value:
                await b.poke('byte', new)

        log, stops = await with_timeout(cocotb.start_soon(
            b.run(ops, on_hit, half=rng.choice([40, 80, 200]))), 10, 'ms')
        assert not todo, ('stops missed', todo)
        assert log == want_log, (log, want_log)
        assert b.target.regs == regs
        total += stops
    dut._log.info('%d stops', total)
    assert total >= 3
