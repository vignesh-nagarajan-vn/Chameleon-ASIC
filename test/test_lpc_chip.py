"""The LPC bus through the chip pins (public draw #75): the chip is the host and
does a memory write and a memory read against a model of the peripheral."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, out, pull_up, rng, stack, named

SIGROK_ID = 'lpc'
RATE = 15e6
LAD = tuple(bidir(k) for k in range(4))
LFRAME, LCLK = out(1), out(2)
PINS = (LFRAME, LCLK) + LAD
CHANNELS = {name: k for k, name in enumerate(('lframe', 'lclk', 'lad0', 'lad1', 'lad2', 'lad3'))}
READ, WRITE = 0b0100, 0b0110


class Peripheral:
    """Memory. The field with LFRAME# low is START; the clock after it holds the
    type (LPC 1.1, 4.2.1). `late` is the number of clocks to skip there."""

    def __init__(self, b, late=0):
        self.b, self.late, self.memory, self.fields = b, late, {}, []

    def drive(self, nibble):
        for k, p in enumerate(LAD):
            self.b.drive(p, None if nibble is None else nibble >> k & 1)

    async def clock(self):
        """(LFRAME#, LAD) at the next rising clock."""
        await self.b.until(LCLK, 0)
        await self.b.until(LCLK, 1)
        return self.b.pin(LFRAME), sum(self.b.pin(p) << k for k, p in enumerate(LAD))

    async def answer(self, nibbles):
        """One nibble per clock, changed 60 ns after LCLK falls."""
        for nibble in nibbles:
            await self.b.until(LCLK, 0)
            await self.b.wait(0.06)
            self.drive(nibble)
            await self.b.until(LCLK, 1)

    async def run(self):
        while True:
            frame, start = await self.clock()
            if frame:
                continue
            assert start == 0
            for _ in range(self.late):
                await self.clock()
            kind = (await self.clock())[1]
            address = 0
            for _ in range(8):
                address = address << 4 | (await self.clock())[1]
            if kind == WRITE:
                low, high = (await self.clock())[1], (await self.clock())[1]
                self.memory[address] = high << 4 | low
            for _ in range(2):                                 # turn-around
                assert (await self.clock())[1] == 15
            byte = self.memory.get(address, 0xFF)
            reply = [0] if kind == WRITE else [0, byte & 15, byte >> 4]
            await self.answer(reply + [15])
            await self.b.until(LCLK, 0)
            self.drive(None)
            self.fields.append((kind, address, byte))


def cycle(kind, address, byte=0, late=0):
    """One 16-bit item per clock: LAD, LFRAME#, the pins that are driven."""
    drive, free, high = 0x3F << 6, 0x30 << 6, 1 << 4
    items = [drive | high | 15, drive] + [drive | high | 15] * late + [drive | high | kind]
    items += [drive | high | address >> 4 * k & 15 for k in range(7, -1, -1)]
    if kind == WRITE:
        items += [drive | high | v for v in (byte & 15, byte >> 4)]
    items += [drive | high | 15, free | high | 15]             # turn-around
    items += [free | high | 15] * (1 if kind == WRITE else 3)  # SYNC, and the data of a read
    return items + [free | high | 15] * 2                      # turn-around


async def run(dut, label, late=0):
    """A write, a read of the same address and a read of another one. Returns
    (samples, the three (type, address, byte), the bench)."""
    b, r = DrawBench(dut, await reset(dut)), rng(label)
    pull_up(b, *LAD)
    device = Peripheral(b, late)
    await b.load(2, 'lpc/lpc_host.cham', 1 / 15, outs=LAD + (LFRAME, LCLK), ins=LAD,
                 autopush=True, push_bits=8, in_right=False, autopull=True)
    address, other = r.randrange(1 << 32), r.randrange(1 << 32)
    byte, second = r.randrange(256), r.randrange(256)
    device.memory[other] = second
    want = [(WRITE, address, byte), (READ, address, byte), (READ, other, second)]
    items = [w for kind, a, v in want for w in cycle(kind, a, v, late)]
    items += [0xC00 | 0x1F] * (4 - len(items) % 2)
    await b.start(2)
    await b.wait(1)
    begin = b.us()
    cocotb.start_soon(device.run())
    words = [items[k] | items[k + 1] << 16 for k in range(0, len(items), 2)]
    cocotb.start_soon(b.put(2, words))
    got = await b.get(2, len(words))
    nibbles = [n for byte_ in got for n in (byte_ >> 4, byte_ & 15)]
    ends = [sum(len(cycle(k, a, v, late)) for k, a, v in want[:n + 1]) for n in range(3)]
    for end, (kind, _, value) in zip(ends, want):
        if kind == READ:
            assert nibbles[end - 5:end - 2] == [0, value & 15, value >> 4], nibbles
    await b.wait(2)
    assert device.fields == want, (device.fields, want)
    return b.samples(PINS, RATE, start=begin), want, b, begin


def lines(samples):
    return named(SIGROK_ID, stack([(SIGROK_ID, {})], samples, RATE, CHANNELS),
                 'cycle-type', 'addr', 'data')


def said(want):
    out_ = []
    for kind, address, byte in want:
        out_ += [('cycle-type', 'Cycle type: Memory ' + ('read' if kind == READ else 'write')),
                 ('addr', 'Address: 0x%08x' % address), ('data', 'DATA: 0x%02x' % byte)]
    return out_


@cocotb.test(timeout_time=2, timeout_unit='ms')
async def chip_lpc_host(dut):
    """The cycles are right by the model, which follows the document. The drawn
    decoder takes the clock after START for START, so it reads them wrong."""
    samples, want, _, _ = await run(dut, 'host')
    try:
        got = lines(samples)
    except ValueError:                  # a negative shift, for a type without address
        got = None
    assert got != said(want), 'the decoder reads the correct cycle: score it'


@cocotb.test(timeout_time=2, timeout_unit='ms')
async def chip_lpc_decoder_fault(dut):
    """With one clock too many after START, which the document does not allow,
    the decoder reads the types, the addresses and the byte of a read. The byte
    of a write stays wrong: it looks for it after SYNC."""
    samples, want, b, begin = await run(dut, 'fault', late=1)
    got, right = lines(samples), said(want)
    assert got[:2] + got[3:] == right[:2] + right[3:], (got, right)
    assert got[2] == ('data', 'DATA: 0x0f') != right[2] or want[0][2] == 0x0F, got
    clock = [t for t, v in b.edges(LCLK, begin)[1:] if v][26 + 20]
    bad = b.samples(PINS, RATE, start=begin, flip=[(LAD[1], clock - 0.3, clock + 0.3)])
    assert lines(bad) != got, 'a flipped line changes what the decoder prints'
