"""Cross test of programs/sda2506 (sealed list #1) by a session that has not
read the program or its first test. Source: the Siemens data sheet "SDA 2506-5"
of 06.94, opened as text (operations on pages 16 and 17, characteristics on
page 21), and the program's README for the host words."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng

CLK, CE, D = out(0), out(1), bidir(0)
SCALE = 10
TICK = 2.5
READ, WRITE, ERASE, WRITE_AGAIN = 0, 1, 2, 3


class Memory:
    """128 bytes. While CE is high it takes bits on falling clock edges: data
    if any, then the address, then the control bit, each LSB first. In a read
    the falling edge of each clock pulse puts out a bit, 2.5 us later. A
    programming cycle begins with the falling edge of a start pulse, with D
    high for an erase and low for a write, and ends when CE rises."""

    def __init__(self, b, cells, delay=2.5):
        self.b, self.cells, self.delay = b, cells, delay
        self.ops, self.times, self.clash, self.started = [], [], 0, 0
        # At a scaled rate one tick may be a divider step (4 clocks) short.
        self.eps = 0.01 if b.scale == 1 else 0.07 * b.scale
        cocotb.start_soon(self.run())

    async def run(self):
        b = self.b
        bits, clk, ce, d = [], b.pin(CLK), b.pin(CE), b.pin(D)
        out_, job, begin, enable = [], None, None, None
        now = b.us()
        rise = fall = moved = ce_up = now - 1000
        first = True
        while True:
            await b.changed.wait()
            c, e, v, now = b.pin(CLK), b.pin(CE), b.pin(D), b.us()
            if c and not clk:
                assert first or now - fall > 5 - self.eps, 'clock low'
                assert e or now - enable > 5 - self.eps, 'CE to clock'
                first, rise = False, now
            if clk and not c:
                assert 2.5 - self.eps < now - rise < 60, 'clock high'
                fall = now
                if e:
                    assert now - moved > 2.5 - self.eps, 'data setup'
                    bits = (bits + [v])[-16:]
                elif out_:
                    cocotb.start_soon(self.put(out_.pop(0)))
                elif job and begin is None:
                    assert v == (job[0] == 'erase'), 'D has to stay until the start pulse ends'
                    begin = now
                    self.started += 1
            if v != d:
                assert not (e or job and begin is None) or now - fall > 2.5 - self.eps, 'data hold'
                moved = now
            if ce and not e:
                enable = now
                assert len(bits) >= 8                   # a read needs no data
                word = sum(x << k for k, x in enumerate([0] * (16 - len(bits)) + bits))
                data, address, control = word & 255, word >> 8 & 127, word >> 15
                if not control:
                    self.ops.append(('read', address))
                    out_ = [self.cells[address] >> k & 1 for k in range(8)]
                elif v:
                    job = ('erase', address)
                else:
                    job = ('write', address, data)
            if not ce and e:
                b.drive(D, None)
                out_ = []
                if job:
                    assert begin is not None, 'no start pulse'
                    self.ops.append(job)
                    self.times.append(now - begin)
                    self.cells[job[1]] = 255 if job[0] == 'erase' else self.cells[job[1]] & job[2]
                    job = begin = None
            clk, ce, d = c, e, b.pin(D)         # the memory may have let go of D

    async def put(self, level):
        b = self.b
        b.drive(D, 1)
        await b.wait(self.delay)
        if int(b.dut.uio_oe.value) & 1:
            self.clash += 1
        b.drive(D, 0 if level == 0 else None)


async def bench(dut, cells, scale=SCALE):
    b = Bench(dut, await reset(dut), scale=scale, od=[D])
    await b.load(0, 'sda2506/sda2506.cham', TICK, outs=[CLK, D, CE], ins=[None, D],
                 side_base=0, out_base=1, in_base=1)
    m = Memory(b, cells)
    await b.start(0)
    await b.wait(50)
    return b, m


def word(op, address, data=0):
    return op | data << 2 | address << 10 | (op != READ) << 17


@cocotb.test()
async def cross_sda2506_cells(dut):
    """Erase and write by both forms, then reads, all queued, with the first
    and the last address. The memory answers
    at the limit of its data delay, 2.5 us after the clock."""
    r = rng('sda2506')
    cells = [r.randrange(256) for _ in range(128)]
    b, m = await bench(dut, cells)
    want, todo, answers, ops = list(cells), [], [], []
    for address, data in ((0, 0x01), (127, 0x80)):
        todo += [word(ERASE, address, data), word(WRITE_AGAIN, address, data), word(READ, address)]
        want[address] = data
        answers += [0x100, 0x100, data]
        ops += [('erase', address), ('write', address, data), ('read', address)]
    address, data = r.randrange(128), r.randrange(256)
    todo += [word(WRITE, address, data), word(READ, address), word(READ, address ^ 127)]
    want[address] &= data
    answers += [0x100, want[address], want[address ^ 127]]
    ops += [('write', address, data), ('read', address), ('read', address ^ 127)]
    got = []

    async def collect():
        got.extend(await b.get(0, len(answers)))
    task = cocotb.start_soon(collect())
    await b.put(0, todo)
    await task
    assert m.ops == ops, (m.ops, ops)
    assert got == answers, ([hex(g) for g in got], [hex(a) for a in answers])
    assert cells == want
    assert not m.clash, 'the chip drives D while the memory does'
    assert all(10_000 <= t <= 20_000 for t in m.times), m.times


@cocotb.test()
async def cross_sda2506_after_a_pause(dut):
    """Operations one by one with long pauses, and a read between the erase
    and the write that repeats what the erase entered."""
    r = rng('sda2506 pause')
    b, m = await bench(dut, [0x5A] * 128)
    for op, address, data, want in ((READ, 1, 0, 0x5A), (ERASE, 1, 0x3C, 0x100), (READ, 1, 0, 0xFF),
                                    (WRITE, 1, 0x3C, 0x100), (READ, 1, 0, 0x3C), (READ, 2, 0, 0x5A)):
        await b.put(0, [word(op, address, data)])
        assert await b.get(0, 1) == [want], (op, address, m.ops)
        await b.wait(r.uniform(10, 3000))
        assert b.pin(CE) == 1 or op == READ, 'programming goes on after its answer'
    assert all(10_000 <= t <= 20_000 for t in m.times), m.times


@cocotb.test(expect_fail=True)
async def cross_sda2506_real_rate(dut):
    """FV-26. A read and the start of an erase at the real rate, against the
    limits of page 21 with no slack. The README's divider of 37.5 makes ticks
    of 2.47 and 2.53 us, and the data hold time of one tick is 2.5 at least."""
    r = rng('sda2506 real')
    cells = [r.randrange(256) for _ in range(128)]
    b, m = await bench(dut, cells, scale=1)
    address = r.randrange(128)
    await b.put(0, [word(READ, address), word(ERASE, address ^ 0x55, 0xA5)])
    assert await b.get(0, 1) == [cells[address]]
    await b.wait(400)
    assert m.started == 1 and m.ops == [('read', address)]
