"""SDA 2506 EEPROM controller through the Tiny Tapeout pins (sealed list #1).
The memory model follows the Siemens datasheet (06.94), not the program."""

import cocotb

from test import reset, oracle
from blind_bench import Bench, annotations, bidir, out, rng

SIGROK_ID = 'sda2506'
CLK, CE, D = out(0), out(2), bidir(0)
READ, WRITE, ERASE, WRITE_AGAIN = range(4)
SCALE = 10                    # 12 ms of programming time are 1.2 ms here
RATE = 1e6
MIN_US = {'high': 2.5, 'low': 5, 'ce': 5, 'setup': 2.5}


def word(op, addr=0, data=0):
    return op | data << 2 | addr << 10 | (op != READ) << 17


class Memory:
    """The datasheet's shift register, control bit and erase or write cycle."""

    def __init__(self, b, cells):
        self.b, self.cells, self.errors, self.done = b, dict(cells), [], []
        cocotb.start_soon(self.run())

    def least(self, name, since, what):
        if self.b.us() - since < MIN_US[name] * 0.99:
            self.errors.append('%s: %.2f us' % (what, self.b.us() - since))

    async def run(self):
        b, sr = self.b, [0] * 16
        old, moved = [b.pin(p) for p in (CLK, CE, D)], [b.us()] * 3
        reading, start, op = None, None, None
        while True:
            await b.changed.wait()
            now = [b.pin(p) for p in (CLK, CE, D)]
            clk, ce, d = now
            if ce and not old[1] and start is not None:         # end of a cycle
                took = (b.us() - start) / 1000
                if not 10 <= took <= 20:
                    self.errors.append('%s for %.1f ms' % (op, took))
                addr, data = self.addr(sr), self.value(sr[:8])
                self.cells[addr] = 0xFF if op == 'erase' else self.cells[addr] & data
                self.done.append((op, addr))
            if ce and not old[1]:
                reading = start = op = None
                b.drive(D, None)
            if clk and not old[0]:
                self.least('low', moved[0], 'clock low')
                self.least('ce', moved[1], 'CE to clock')
            if not clk and old[0]:
                self.least('high', moved[0], 'clock high')
                if ce:
                    self.least('setup', moved[2], 'data before the falling edge')
                    sr = sr[1:] + [d]
                elif sr[15]:
                    if start is None:
                        start, op = b.us(), 'erase' if d else 'write'
                else:
                    if reading is None:
                        byte = self.cells.get(self.addr(sr), 0xFF)
                        reading = [byte >> k & 1 for k in range(8)]
                    await b.wait(1)
                    b.drive(D, 0 if reading and not reading.pop(0) else 1)
            if d != old[2] and ce and clk and old[0]:
                self.errors.append('D changed while the clock was high')
            for k in range(3):
                if now[k] != old[k]:
                    moved[k] = b.us()
            old = [b.pin(p) for p in (CLK, CE, D)]

    @staticmethod
    def value(bits):
        return sum(v << k for k, v in enumerate(bits))

    def addr(self, sr):
        return self.value(sr[8:15])


async def setup(dut, cells):
    b = Bench(dut, await reset(dut), scale=SCALE, od=[D])
    await b.load(0, 'sda2506/sda2506.cham', 8 / 3, outs=[CLK, D, CE], ins=[None, D],
                 out_base=1, in_base=1)
    await b.start(0)
    return b, Memory(b, cells)


def decoded(b, flip=()):
    samples = b.samples([CLK, D, CE], RATE, flip=flip)
    return oracle.decode(SIGROK_ID, samples, RATE, {'clk': 0, 'd': 1, 'ce': 2},
                         annotations=True)


@cocotb.test(skip=oracle is None)
async def chip_sda2506(dut):
    """Reads, an erase and write of one entry, a separate erase and write,
    queued back to back. The memory's cells and sigrok both have to agree."""
    r = rng('sda2506')
    a, c = r.sample(range(128), 2)
    first, second, third = (r.randrange(256) for _ in range(3))
    b, mem = await setup(dut, {a: first, c: second})
    cocotb.start_soon(b.put(0, [word(READ, a), word(READ, c), word(ERASE, a, third),
                                word(WRITE_AGAIN), word(READ, a), word(ERASE, c),
                                word(WRITE, c, first), word(READ, c)]))
    got = await b.get(0, 8)
    await b.wait(50)
    assert got == [first, second, 0x100, 0x100, third, 0x100, 0x100, first], got
    assert mem.done == [('erase', a), ('write', a), ('erase', c), ('write', c)]
    assert mem.errors == [], mem.errors
    ann = decoded(b)
    assert annotations(ann, 2) == ['read'] * 2 + [
        'Erase: %02X' % a, 'Write to %02X: %02X' % (a, third), 'read',
        'Erase: %02X' % c, 'Write to %02X: %02X' % (c, first), 'read']
    data = [t for t in annotations(ann, 3) if ':' not in t]
    assert data == ['%02X' % v for v in (first, second, third, first)], data
    assert b.fights == 0


@cocotb.test(skip=oracle is None)
async def chip_sda2506_negative(dut):
    """One address bit inverted on the wire: sigrok reads another address and
    another byte than the ones sent."""
    b, _ = await setup(dut, {0x35: 0xA6})
    await b.put(0, [word(READ, 0x35)])
    assert await b.get(0, 1) == [0xA6]
    await b.wait(20)
    rises = [t for t, v in b.edges(CLK) if v]
    good, bad = decoded(b), decoded(b, [(D, rises[2] - 1, rises[2] + 2)])
    assert 'addr: 35' in annotations(good, 3) and 'A6' in annotations(good, 3)
    assert 'addr: 31' in annotations(bad, 3) and 'addr: 35' not in annotations(bad, 3)
    bad = decoded(b, [(D, rises[8] + 5, rises[9] - 1)])
    assert 'A7' in annotations(bad, 3) and 'A6' not in annotations(bad, 3)
