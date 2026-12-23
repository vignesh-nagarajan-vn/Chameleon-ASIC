"""Breakpoints on a serial line (programs/uart_break) through the chip pins.

Two lines cross the chip, one in each direction. A direction either has its own
copy of the program and two engines, or goes straight through the crossbar.
Senders and receivers are models of a UART with hardware flow control. sigrok's
uart decoder reads every wire on both sides.
"""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, with_timeout

from test import reset, ROOT, oracle, CLOCK_HZ, GATES, IRQ
from i2c_bus import Controller, Target
from chameleon import asm, host, serialbreak, wirebreak

with open(os.path.join(ROOT, 'programs', 'uart_break', 'uart_break.cham')) as f:
    SOURCE = f.read()
BAUD = 460800
BIT = 60e6 / BAUD


class Sender:
    """Drives a line. Looks at its flow control input before every byte, and
    may send up to `late` more bytes after it was told to stop, as a UART
    with a FIFO does."""

    def __init__(self, bit=BIT, late=0):
        self.bit, self.late, self.data = bit, late, []
        self.frame, self.at, self.over = None, 0.0, 0

    def step(self, stop):
        if self.frame is None and self.data:
            self.over = self.over + 1 if stop else 0
            if self.over <= self.late:
                byte = self.data.pop(0)
                self.frame = [0] + [byte >> k & 1 for k in range(8)] + [1]
                self.at = 0.0
            else:
                self.over -= 1
        if self.frame is None:
            return 1
        level = self.frame[int(self.at / self.bit)]
        self.at += 1
        if self.at >= 10 * self.bit:
            self.frame = None
        return level


class Line:
    """One direction. ui_in[k] is the line from the sender and ui_in[k + 1]
    the receiver's flow control; uo_out[k] is the line to the receiver and
    uo_out[k + 1] the flow control to the sender."""

    def __init__(self, k, engines, base, sender):
        self.k, self.engines, self.sender = k, engines, sender
        self.program = asm.assemble_one(SOURCE, base=base) if engines else None
        self.wires = {'from sender': [], 'to receiver': []}
        self.stop = 0                       # the receiver is not ready

    async def load(self, spi, baud=BAUD):
        if not self.engines:
            for out, pin in ((self.k, self.k), (self.k + 1, self.k + 1)):
                await spi.write(host.xbar_out_addr(out),
                                [host.route(host.src_pass(host.in_pin_ui(pin)))])
            return
        p, (rx, tx) = self.program, self.engines
        await spi.write(p.base, p.words)
        await spi.write(host.xbar_out_addr(self.k), [host.route(host.src_engine(tx, 0))])
        await spi.write(host.xbar_out_addr(self.k + 1), [host.route(host.src_engine(tx, 1))])
        await spi.write(host.xbar_in_addr(rx), [host.input_selects([host.in_pin_ui(self.k)])])
        await spi.write(host.xbar_in_addr(tx), [host.input_selects([host.in_pin_ui(self.k + 1)])])
        for engine, words in zip(self.engines, serialbreak.configs(p, baud)):
            await spi.write(host.engine_addr(engine, host.CFG0), words)
        for engine in self.engines:
            await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])


class Bench:
    def __init__(self, dut, spi, lines):
        self.dut, self.spi, self.lines = dut, spi, lines

    async def wires(self):
        while True:
            await FallingEdge(self.dut.clk)
            out = int(str(self.dut.uo_out.value)[2:], 2)    # MISO and IRQ may be unknown early
            for line in self.lines:
                level = line.sender.step(out >> line.k + 1 & 1)
                self.spi._pin(line.k, level)
                self.spi._pin(line.k + 1, line.stop)
                line.wires['from sender'].append(level)
                line.wires['to receiver'].append(out >> line.k & 1)

    def bytes_on(self, line, side):
        out = oracle.decode('uart', line.wires[side], CLOCK_HZ,
                            {'rx': 0}, {'baudrate': BAUD, 'parity': 'none'})
        bad = [p for _, _, p in out if p[0] in ('INVALID STOPBIT', 'INVALID STARTBIT', 'BREAK')]
        assert not bad, (side, bad)
        return bytes(p[2][0] for _, _, p in out if p[0] == 'DATA')

    async def quiet(self, bits=60):
        """Until no line has moved for `bits` bit times from now on."""
        n = int(bits * BIT)
        await ClockCycles(self.dut.clk, n)
        while any(l.sender.data or l.sender.frame or
                  not all(l.wires['to receiver'][-n:]) for l in self.lines):
            await ClockCycles(self.dut.clk, 200)

    def frozen(self):
        return str(self.dut.uo_out.value)[7 - IRQ] == '1'

    async def stop(self):
        while not self.frozen():
            await ClockCycles(self.dut.clk, 20)

    async def arm(self, line, base, words):
        for addr, part in serialbreak.writes(base, words):
            await self.spi.write(addr, part)

    async def peek(self, line, label):
        return (await self.spi.read(line.program.labels[label]))[0]

    async def queue(self, line):
        """(addresses, bytes) that wait behind the stop."""
        head, tail = await self.peek(line, 'head'), await self.peek(line, 'tail')
        at = serialbreak.waiting(line.program, head, tail)
        return at, bytes([(await self.spi.read(a))[0] for a in at])

    async def go(self, line):
        await self.spi.write(host.engine_addr(line.engines[1], host.CONTROL),
                             [host.CTRL_STICKY_CLEAR])
        await self.spi.write(line.program.labels['hold'], [0])


async def bench(dut, senders, both=False):
    """`both` puts the program on both directions. Then all four engines run and
    the host cannot reach the memory (host-interface.md 3.1)."""
    spi = await reset(dut)
    for k in range(4):
        spi._pin(k, 1 if k in (0, 2) else 0)
    lines = [Line(2 * n, (2 * n, 2 * n + 1) if both or not n else None, 256 * n, s) for n, s in enumerate(senders)]
    b = Bench(dut, spi, lines)
    cocotb.start_soon(b.wires())
    for line in lines:
        await line.load(spi)
    await spi.write(host.global_addr(host.G_IRQ_MASK), [1 << 1 | both << 3])
    await ClockCycles(dut.clk, 400)
    return b


@cocotb.test(skip=GATES)  # long: gates.yaml runs it on the netlist
async def chip_uart_break_transparent(dut):
    """Both directions at once, back to back, 2 % fast and 2 % slow: every byte
    arrives, and the wires decode the same on both sides of the chip."""
    rng = random.Random(1)
    b = await bench(dut, [Sender(BIT * .98, late=16), Sender(BIT * 1.02)], both=True)
    sent = [bytes([0, 255, 0x55]) + rng.randbytes(117), rng.randbytes(120)]
    for line, data in zip(b.lines, sent):
        line.sender.data = list(data)
    await with_timeout(cocotb.start_soon(b.quiet()), 10, 'ms')
    assert not b.frozen()
    for line, data in zip(b.lines, sent):
        assert b.bytes_on(line, 'from sender') == data
        assert b.bytes_on(line, 'to receiver') == data


@cocotb.test()
async def chip_uart_break_edit(dut):
    """The first r of a line stops the wire. The rest of the line queues up
    behind it, the host turns rm into ls, and the receiver gets that. The
    other direction does not notice."""
    b = await bench(dut, [Sender(late=16), Sender()])
    line, other = b.lines
    text = b'echo rrr\nrm -rf /data\n'
    chatter = bytes(range(32, 90))
    await b.arm(line, *serialbreak.pair(line.program, 0, 10, ord('r')))
    line.sender.data, other.sender.data = list(text), list(chatter)
    await with_timeout(cocotb.start_soon(b.stop()), 5, 'ms')
    await ClockCycles(dut.clk, int(14 * 10 * BIT))
    seen = len(line.wires['to receiver'])
    await ClockCycles(dut.clk, 30_000)
    assert all(line.wires['to receiver'][seen:]), 'the line rests while it is stopped'
    assert b.bytes_on(line, 'to receiver') == b'echo rrr\n'
    at, waiting = await b.queue(line)
    assert waiting == b'rm -rf /data\n'
    assert await b.peek(line, 'key') == 10 << 8 | ord('r')
    for a, byte in zip(at, b'ls'):
        await b.spi.write(a, [byte])
    await b.go(line)
    await with_timeout(cocotb.start_soon(b.quiet()), 5, 'ms')
    assert not b.frozen()
    assert b.bytes_on(line, 'from sender') == text
    assert b.bytes_on(line, 'to receiver') == b'echo rrr\nls -rf /data\n'
    assert b.bytes_on(other, 'to receiver') == chatter


@cocotb.test(skip=GATES)  # long: gates.yaml runs it on the netlist
async def chip_uart_break_long_stop(dut):
    """A stop that is longer than the ring: flow control holds the sender, also
    one that sends 16 more bytes, and nothing is lost."""
    b = await bench(dut, [Sender(late=16)])
    line, = b.lines
    data = bytes(random.Random(2).randrange(128, 256) for _ in range(150))
    data = data[:20] + b'#' + data[20:]
    await b.arm(line, *serialbreak.value(line.program, 3, ord('#')))
    line.sender.data = list(data)
    await with_timeout(cocotb.start_soon(b.stop()), 5, 'ms')
    await ClockCycles(dut.clk, int(90 * 10 * BIT))
    left = len(line.sender.data)
    await ClockCycles(dut.clk, int(20 * 10 * BIT))
    assert len(line.sender.data) == left > 60, 'the sender waits'
    _, waiting = await b.queue(line)
    assert waiting == data[20:len(data) - left] and 44 <= len(waiting) <= 63
    await b.go(line)
    await with_timeout(cocotb.start_soon(b.quiet()), 8, 'ms')
    assert b.bytes_on(line, 'to receiver') == data


@cocotb.test()
async def chip_uart_break_receiver_waits(dut):
    """The receiver's own flow control works through the chip: the byte in
    flight ends, no other starts, and the sender is held in turn."""
    b = await bench(dut, [Sender()])
    line, = b.lines
    data = random.Random(3).randbytes(100)
    line.sender.data = list(data)
    await ClockCycles(dut.clk, int(12.5 * 10 * BIT))
    line.stop = 1
    await ClockCycles(dut.clk, int(10 * BIT))
    seen = len(line.wires['to receiver'])
    await ClockCycles(dut.clk, int(80 * 10 * BIT))
    assert all(line.wires['to receiver'][seen:])
    assert line.sender.data, 'the sender is held'
    line.stop = 0
    await with_timeout(cocotb.start_soon(b.quiet()), 8, 'ms')
    assert b.bytes_on(line, 'to receiver') == data


@cocotb.test()
async def chip_uart_break_step_and_remove(dut):
    """Step byte by byte, then take the step away while the line is stopped."""
    b = await bench(dut, [Sender()])
    line, = b.lines
    await b.arm(line, *serialbreak.every_byte(line.program, 3))
    line.sender.data = list(b'abcdef')
    for byte in b'abc':
        await with_timeout(cocotb.start_soon(b.stop()), 5, 'ms')
        assert (await b.queue(line))[1][0] == byte
        if byte == ord('c'):
            await b.arm(line, *serialbreak.empty(line.program, 3))
            await b.spi.write((await b.queue(line))[0][0], [ord('C')])
        await b.go(line)
    await with_timeout(cocotb.start_soon(b.quiet()), 5, 'ms')
    assert not b.frozen()
    assert b.bytes_on(line, 'to receiver') == b'abCdef'


@cocotb.test()
async def chip_uart_break_with_i2c_break(dut):
    """Both breakpoint programs on one chip. A stop on the serial line does not
    touch the I2C bus, a stop on the I2C bus does not touch the serial line,
    and each value is changed while the other bus is stopped too."""
    b = await bench(dut, [Sender()])
    line, spi, e = b.lines[0], b.spi, 2
    with open(os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham')) as f:
        i2c = asm.assemble_one(f.read(), base=256)
    await spi.write(i2c.base, i2c.words)
    await spi.write(i2c.labels['halfbit'], [20])
    for k in range(4):
        src = host.src_engine(e, k)
        await spi.write(host.xbar_bidir_addr(k), [host.route(src, oe_src=src)])
    await spi.write(host.xbar_in_addr(e),
                    [host.input_selects([host.in_pin_uio(k) for k in range(4)])])
    await spi.write(host.engine_addr(e, host.CFG0), host.cfg_words(
        i2c.config(), 0x100, in_base=1, in_right=False, out_base=3, out_right=False))
    await spi.write(host.global_addr(host.G_IRQ_MASK), [1 << 1 | 1 << e])
    target = Target(0x48, [21] * 256)
    ctrl = Controller([], half=80)

    async def i2c_wires():
        up = down = (False, False)
        while True:
            await FallingEdge(dut.clk)
            oe = int(dut.uio_oe.value)
            v = [int(not (p or oe >> k & 1)) for k, p in enumerate(up + down)]
            dut.uio_in.value = sum(x << k for k, x in enumerate(v))
            up, down = ctrl.step(tuple(v[:2])), target.step(tuple(v[2:]))

    cocotb.start_soon(i2c_wires())
    await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 200)
    for part in wirebreak.writes(*wirebreak.breakpoint(i2c, 0, 0x48, 0, True)):
        await spi.write(*part)
    await b.arm(line, *serialbreak.pair(line.program, 0, 10, ord('r')))

    async def stopped(engine):
        while not (await spi.read(host.global_addr(host.G_IRQ_STATUS)))[0] >> engine & 1:
            pass

    line.sender.data = list(b'rm -rf /data\n')
    await with_timeout(cocotb.start_soon(stopped(1)), 5, 'ms')
    ctrl = Controller([('start',), ('write', 0x90), ('write', 0), ('start',),
                       ('write', 0x91), ('read', False), ('stop',)], half=80)
    await with_timeout(cocotb.start_soon(stopped(e)), 5, 'ms')
    assert len(line.sender.data) == 0 and not ctrl.done
    await spi.write(i2c.labels['byte'], [91])
    for a, byte in zip((await b.queue(line))[0], b'ls'):
        await spi.write(a, [byte])
    await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_STICKY_CLEAR])
    await spi.write(host.global_addr(host.G_FLAGS_SET), [wirebreak.RESUME_FLAG])
    while not ctrl.done:
        await ClockCycles(dut.clk, 100)
    assert [v[1] for v in ctrl.log if v[0] == 'read'] == [91]
    assert not b.bytes_on(line, 'to receiver'), 'the serial line is still stopped'
    await b.go(line)
    await with_timeout(cocotb.start_soon(b.quiet()), 5, 'ms')
    assert b.bytes_on(line, 'to receiver') == b'ls -rf /data\n'


@cocotb.test(skip=GATES)  # long: gates.yaml runs it on the netlist
async def chip_uart_break_random(dut):
    """Random bytes, breakpoints, edits of the queue, clock errors and a
    receiver that says stop at random times. A predictor written from the
    README says before which byte the line must stop and what arrives.
    BLIND_SEED picks another run."""
    rng = random.Random(int(os.environ.get('BLIND_SEED', '1')) * 1000 + 18)
    b = await bench(dut, [Sender(BIT * rng.uniform(.98, 1.02), late=rng.choice([0, 16]))])
    line, = b.lines
    letters = [0x00, 0x0A, 0x55, 0x72, 0xFF]
    data = [rng.choice(letters + [rng.randrange(256)]) for _ in range(90)]
    slots = [None] * serialbreak.SLOTS

    async def rearm(k):
        p, a, c = line.program, rng.choice(letters), rng.choice(letters)
        kind = rng.choice(['empty', 'value', 'pair', 'pair', 'every'])
        slots[k] = {'empty': None, 'value': lambda before, byte: byte == a,
                    'pair': lambda before, byte: (before, byte) == (a, c),
                    'every': lambda before, byte: True}[kind]
        await b.arm(line, *{'empty': lambda: serialbreak.empty(p, k),
                            'value': lambda: serialbreak.value(p, k, a),
                            'pair': lambda: serialbreak.pair(p, k, a, c),
                            'every': lambda: serialbreak.every_byte(p, k)}[kind]())

    async def receiver():
        while True:
            await ClockCycles(dut.clk, rng.randrange(1, int(60 * BIT)))
            line.stop = int(rng.random() < .3)

    for k in range(serialbreak.SLOTS):
        await rearm(k)
    cocotb.start_soon(receiver())
    line.sender.data = list(data)
    at, before, stops = 0, 0x0A, 0           # the first byte starts a line
    while True:
        while at < len(data) and not any(s and s(before, data[at]) for s in slots):
            before, at = data[at], at + 1
        if at == len(data):
            break
        await with_timeout(cocotb.start_soon(b.stop()), 20, 'ms')
        stops += 1
        await ClockCycles(dut.clk, rng.choice([0] * 9 + [int(60 * 10 * BIT)]))
        assert await b.peek(line, 'key') == before << 8 | data[at], (at, before, data[at])
        where = serialbreak.waiting(line.program, await b.peek(line, 'head'),
                                    await b.peek(line, 'tail'))[:rng.choice([1, 2, 6])]
        waiting = [(await b.spi.read(a))[0] for a in where]
        assert waiting and waiting == data[at:at + len(waiting)], at
        for k, a in enumerate(where):
            if rng.random() < .15:
                data[at + k] = rng.choice(letters)
                await b.spi.write(a, [data[at + k]])
        if rng.random() < .5:
            await rearm(rng.randrange(serialbreak.SLOTS))
        await b.go(line)
        before, at = data[at], at + 1
    await with_timeout(cocotb.start_soon(b.quiet(120)), 40, 'ms')
    assert not b.frozen(), 'a stop too many'
    assert b.bytes_on(line, 'to receiver') == bytes(data)
    dut._log.info('%d stops', stops)
    assert stops >= 5
