"""Cross test of programs/sle44xx (sealed list #29), written without reading
the program or its first test.

Source: no data sheet could be opened in this session. The card model follows
general knowledge of the SLE 4442: start and stop conditions, commands LSB
first, taken on the rising edge, data that change after the falling edge,
answer-to-reset, break, and processing with I/O at 0. The host words are those
of the README."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng

CLK, RST, IO = out(0), out(1), bidir(0)
SCALE = 8
ATR = [0xA2, 0x13, 0x10, 0x91]


def bits_of(data):
    return [v >> k & 1 for v in data for k in range(8)]


class Card:
    def __init__(self, b, main, busy=40):
        self.b, self.main, self.busy = b, main, busy
        self.security, self.open = [7, 0x11, 0x22, 0x33], False
        self.match, self.mode, self.log, self.errors = set(), 'idle', [], []
        self.used = None
        cocotb.start_soon(self.run())

    def execute(self, cmd):
        ctl, addr, data = cmd
        self.log.append((ctl, addr, data))
        if ctl == 0x30:
            return bits_of(self.main[addr:])
        if ctl == 0x31:
            return bits_of([self.security[0]] + (self.security[1:] if self.open else [0] * 3))
        if ctl == 0x34:
            return [1] * 32
        if ctl == 0x38 and self.open:
            self.main[addr] = data
            return self.busy
        if ctl == 0x39 and addr == 0:
            old = self.security[0]
            if data & ~old and len(self.match) < 3:
                return 2                      # no erase before the comparison
            if data & ~old:
                self.open = True
            self.used = old & ~data & 7 or self.used
            self.security[0] = data & 7
            return self.busy
        if ctl == 0x33 and self.used and data == self.security[addr]:
            self.match.add(addr)
            return self.busy
        return 2

    async def run(self):
        b, old, bits, queue, armed = self.b, (0, 1, 0), [], [], False
        while True:
            await b.changed.wait()
            now = clk, io, rst = b.pin(CLK), b.pin(IO), b.pin(RST)
            if rst and not old[2]:                              # break
                if self.mode == 'out' and clk:
                    self.errors.append('break with CLK high')
                b.drive(IO, None)
                self.mode, armed = 'idle', False
            elif rst and clk and not old[0]:
                armed = True
            elif old[2] and not rst and armed:                  # answer-to-reset
                self.mode, queue, armed = 'out', bits_of(ATR), False
                b.drive(IO, queue.pop(0))
            elif rst:
                pass
            elif self.mode in ('idle', 'cmd') and clk and old[0] and io != old[1]:
                if not io:
                    self.mode, bits = 'cmd', []
                elif self.mode == 'cmd':
                    if len(bits) != 25:
                        self.errors.append('%d clocks in a command' % len(bits))
                    cmd = [sum(v << k for k, v in enumerate(bits[n:n + 8]))
                           for n in (0, 8, 16)]
                    queue = self.execute(cmd)
                    self.mode = 'out' if isinstance(queue, list) else 'busy'
            elif self.mode == 'cmd' and clk and not old[0]:
                bits.append(io)
            elif old[0] and not clk and self.mode == 'out':
                b.drive(IO, queue.pop(0) if queue else None)
                if b.ext[IO] is None:
                    self.mode = 'idle'
            elif old[0] and not clk and self.mode == 'busy':
                queue -= 1
                b.drive(IO, 0 if queue >= 0 else None)
                if queue < 0:
                    self.mode = 'idle'
            old = (b.pin(CLK), b.pin(IO), b.pin(RST))


async def reader(dut, main, **kw):
    b = Bench(dut, await reset(dut), scale=SCALE, od=[IO])
    card = Card(b, main, **kw)
    await b.load(0, 'sle44xx/sle44xx_reader.cham', 2.5, outs=[CLK, IO, RST],
                 ins=[None, IO], od=[IO], out_base=1, in_base=1, side_base=0)
    await b.start(0)
    return b, card


async def read(b, count, ctl, addr=0, stop=0):
    await b.put(0, [count, ctl | addr << 8 | stop << 24])
    return await b.get(0, count)


async def write(b, ctl, addr, data):
    await b.put(0, [0, ctl | addr << 8 | data << 16])
    return (await b.get(0, 1))[0]


@cocotb.test()
async def cross_sle44xx_reads(dut):
    """Answer-to-reset twice, the end of the memory without a break, a read
    left by a break, and a command right after each."""
    r = rng('cross sle')
    main = [r.randrange(256) for _ in range(256)]
    b, card = await reader(dut, list(main))
    for _ in range(2):
        await b.put(0, [0x10004])
        assert await b.get(0, 4) == ATR
    assert await read(b, 6, 0x30, 250) == main[250:]
    assert await read(b, 1, 0x30, 255) == main[255:]
    assert await read(b, 3, 0x30, 0, stop=1) == main[:3]
    assert await read(b, 4, 0x31) == [7, 0, 0, 0]
    await b.put(0, [0x30001])
    assert await b.get(0, 1) == ATR[:1]
    assert await read(b, 4, 0x34) == [255] * 4
    assert await read(b, 2, 0x30, 128, stop=1) == main[128:130]
    assert not card.errors, card.errors
    assert [c[:2] for c in card.log] == [(0x30, 250), (0x30, 255), (0x30, 0), (0x31, 0),
                                         (0x34, 0), (0x30, 128)], card.log


@cocotb.test()
async def cross_sle44xx_code_and_write(dut):
    """A write before the code is refused. A wrong first try costs one bit of
    the counter, the second opens the card, and the write is read back."""
    b, card = await reader(dut, [0xFF] * 256)
    assert await write(b, 0x38, 0x40, 0) <= 8
    for code, counter in (((0x11, 0x99, 0x33), 6), ((0x11, 0x22, 0x33), 4)):
        assert await write(b, 0x39, 0, counter) > 8
        count = [await write(b, 0x33, k + 1, v) for k, v in enumerate(code)]
        assert [c > 8 for c in count] == [v == w for v, w in zip(code, (17, 34, 51))], count
        if code[1] == 0x99:
            card.match.clear()
    done = await write(b, 0x39, 0, 7)
    assert abs(done - card.busy) <= 2, done
    assert await read(b, 4, 0x31) == [7, 0x11, 0x22, 0x33]
    for addr, value in ((0, 0), (255, 0xA5), (128, 1)):
        assert await write(b, 0x38, addr, value) > 8
        assert await read(b, 1, 0x30, addr, stop=1) == [value]
    assert not card.errors, card.errors
