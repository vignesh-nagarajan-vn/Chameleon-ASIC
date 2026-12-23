"""T55xx RFID reader-to-tag commands, reader and tag side, through the Tiny
Tapeout pins (sealed list #26). A field clock is 8 us at 125 kHz. The reader
runs at 60 times that rate (8 chip clocks) and the tag at 30 times (16)."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 't55xx'
FOLDER = os.path.join(ROOT, 'programs', 't55xx')
READER_FC, TAG_FC = 8, 16      # chip clocks in a field clock
START_GAP, WRITE_GAP, ZERO, ONE = 30, 10, 24, 54    # field clocks
HOLD = 80                      # field clocks after a command
ERROR = 0x100


def field(value, width):
    return [value >> (width - 1 - k) & 1 for k in range(width)]


def write_bits(data, addr, lock=0, page=0, password=None):
    """Standard or protected write (reader commands)."""
    bits = [1, page]
    if password is not None:
        bits += field(password, 32)
    return bits + [lock] + field(data, 32) + field(addr, 3)


RESET_BITS = [0, 0]


def reader_words(bits, hold=HOLD):
    words = [(len(bits) - 1) << 16 | hold - 1]
    for k in range(0, len(bits), 32):
        chunk = bits[k:k + 32]
        words.append(sum(b << (31 - i) for i, b in enumerate(chunk)))
    return words


def sigrok(samples, clocks_per_fc):
    """Field annotations of the decoder: (name, value) pairs. The decoder
    prints a command when it sees a later edge, so the recording must go on
    for more than 64 field clocks. w_gap is the shortest write gap of the
    ATA5577C data sheet, table 4-5: the decoder's default, 20, is above the
    typical gap of 10 that the reader sends."""
    cls = oracle.get_decoder(SIGROK_ID)
    out = oracle.decode(SIGROK_ID, samples, 125000 * clocks_per_fc, {'data': 0},
                        {'em4100_decode': 'off', 'w_gap': 8}, annotations=True)
    names = {'opcode', 'lock', 'data', 'password', 'address'}
    fields = [(cls.annotations[a][0], t[-1]) for _, _, (a, t) in out
              if cls.annotations[a][0] in names]
    config = [t[0] for _, _, (a, t) in out if cls.annotations[a][0] == 'bitrate']
    return fields, config


def expected(data, addr, lock=0, page=0, password=None):
    fields = [('opcode', '1%d' % page)]
    if password is not None:
        fields.append(('password', '%X' % password))
    return fields + [('lock', '%d' % lock), ('data', '%X' % data), ('address', '%d' % addr)]


def intervals(samples, fc):
    """The line as alternating field-on lengths and gaps in field clocks, and
    a check of the carrier: 50% duty at the field clock."""
    edges = [k for k in range(1, len(samples)) if samples[k] != samples[k - 1]]
    if samples[edges[0]] == 0:
        edges = edges[1:]
    on, gaps, count = [], [], 0
    for rise, fall, following in zip(edges[::2], edges[1::2], edges[2::2]):
        assert fall - rise == fc // 2, 'carrier high time'
        low = following - fall
        count += 1
        if low != fc // 2:
            gap = (low - fc / 2) / fc
            assert gap >= 8, 'neither carrier nor gap: %r' % gap
            on.append(count)
            gaps.append(gap)
            count = 0
    return on, gaps


def commands(on, gaps):
    """Bits of each command, from the exact lengths the reader must send."""
    out = []
    for before, gap in zip(on, gaps):
        if before >= HOLD:                       # read mode ends: start gap
            assert gap == START_GAP, gap
            out.append([])
        else:
            assert gap == WRITE_GAP and before in (ZERO, ONE), (before, gap)
            out[-1].append(int(before == ONE))
    return out


async def start(dut, name, div, **cfg):
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(FOLDER, name))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), div, **cfg))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    return spi


async def level(spi, offset):
    status = await spi.read(host.engine_addr(0, host.FIFO_STATUS))
    return status[0] >> offset & 3


async def run_reader(dut, bit_lists):
    """Send commands back to back from a full FIFO; the recorded coil drive."""
    spi = await start(dut, 't55xx_reader.cham', 0x100, out_right=False,
                      autopull=True, pull_bits=32)
    samples = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            samples.append(int(dut.uo_out.value[0]))

    recorder = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 100 * READER_FC)
    words = [w for bits in bit_lists for w in reader_words(bits)]
    while words:
        if await level(spi, 0) < 2:
            await spi.write(host.engine_addr(0, host.TX_FIFO), [words.pop(0)])
    while await level(spi, 0):
        pass
    last = bit_lists[-1][32 * ((len(bit_lists[-1]) - 1) // 32):]
    await ClockCycles(dut.clk, (len(last) * 80 + HOLD + 80) * READER_FC)
    recorder.cancel()
    return samples


@cocotb.test(skip=oracle is None)
async def chip_t55xx_reader(dut):
    """Configuration write, reset and a write with password, back to back."""
    rng = random.Random(26)
    config = 0x00088040        # RF/32, Manchester, 2 blocks
    data, password = rng.getrandbits(32), rng.getrandbits(32)
    bit_lists = [write_bits(config, 0), RESET_BITS,
                 write_bits(data, 5, lock=1, page=1, password=password)]
    samples = await run_reader(dut, bit_lists)
    on, gaps = intervals(samples, READER_FC)
    assert commands(on, gaps) == bit_lists
    fields, texts = sigrok(samples, READER_FC)
    assert fields == (expected(config, 0) + [('opcode', '00')]
                      + expected(data, 5, 1, 1, password)), fields
    for text in ('Data Bit Rate: RF/32', 'Modulation: Manchester', 'Max-Block: 2'):
        assert text in texts, texts


@cocotb.test(skip=oracle is None)
async def chip_t55xx_reader_negative(dut):
    """The chip's own waveform, damaged: one more field-on time turns a 0
    into a 1, and a gap filled with carrier loses the frame."""
    data = 0x0F0F1234
    samples = await run_reader(dut, [write_bits(data, 3)])
    assert commands(*intervals(samples, READER_FC)) == [write_bits(data, 3)]
    assert sigrok(samples, READER_FC)[0] == expected(data, 3)

    rises = [k for k in range(1, len(samples)) if samples[k] > samples[k - 1]]
    starts = [b for a, b in zip(rises, rises[1:]) if b - a > 2 * READER_FC]
    carrier = [1] * (READER_FC // 2) + [0] * (READER_FC // 2)
    k = starts[3]                                # data bit 31, a 0
    longer = samples[:k] + carrier * (ONE - ZERO) + samples[k:]
    assert sigrok(longer, READER_FC)[0] == expected(data | 1 << 31, 3)
    assert commands(*intervals(longer, READER_FC)) != [write_bits(data, 3)]

    k = starts[4] - WRITE_GAP * READER_FC
    filled = samples[:k] + carrier * WRITE_GAP + samples[starts[4]:]
    assert sigrok(filled, READER_FC)[0] != expected(data, 3)
    try:
        assert commands(*intervals(filled, READER_FC)) == [write_bits(data, 3)]
    except AssertionError:
        pass
    else:
        assert False, 'the timing check passed a missing gap'


class Field:
    """A reader model that drives the coil signal on ui_in[0]."""

    def __init__(self, dut, spi):
        self.dut, self.spi, self.samples = dut, spi, []

    async def on(self, clocks):
        for _ in range(clocks):
            for value in (1, 0):
                self.spi._pin(0, value)
                self.samples += [value] * (TAG_FC // 2)
                await ClockCycles(self.dut.clk, TAG_FC // 2)

    async def gap(self, clocks):
        self.samples += [0] * (clocks * TAG_FC)
        await ClockCycles(self.dut.clk, clocks * TAG_FC)

    async def command(self, bits, start_gap=30, gap=24, zero=24, one=54, hold=70):
        await self.gap(start_gap)
        for bit in bits:
            await self.on(one if bit else zero)
            await self.gap(gap)
        await self.on(hold)


class Listener:
    """Host side of the tag: collects RX words while the field runs."""

    def __init__(self, spi):
        self.spi, self.words = spi, []
        self.task = cocotb.start_soon(self._run())

    async def _run(self):
        while True:
            if await level(self.spi, 2):
                self.words += await self.spi.read(host.engine_addr(0, host.RX_FIFO))

    async def commands(self, counts):
        """Split the words into (bits, status) by the expected bit counts."""
        for _ in range(3000):
            if len(self.words) >= sum((n + 31) // 32 + 1 for n in counts):
                break
            await ClockCycles(self.spi.dut.clk, 20)
        self.task.cancel()
        words, out = list(self.words), []
        for n in counts:
            bits = []
            for k in range(0, n, 32):
                bits += field(words.pop(0), min(32, n - k))
            out.append((bits, words.pop(0)))
        assert not words
        return out


async def start_tag(dut):
    spi = await start(dut, 't55xx_tag.cham', 0x100, in_right=False,
                      autopush=True, push_bits=32)
    return spi, Field(dut, spi), Listener(spi)


@cocotb.test(skip=oracle is None)
async def chip_t55xx_tag(dut):
    """A write with nominal times, then a reset and a password write at the
    corners of the legal ranges."""
    spi, line, rx = await start_tag(dut)
    rng = random.Random(55)
    data, password = rng.getrandbits(32), rng.getrandbits(32)
    first = write_bits(data, 6, lock=1)
    third = write_bits(data ^ 0xFFFFFFFF, 1, password=password)
    await line.on(70)
    await line.command(first)
    await line.command(RESET_BITS, start_gap=50, gap=30, zero=31)
    await line.command(third, start_gap=21, gap=21, zero=17, one=49)
    assert await rx.commands([38, 2, 70]) == [(first, 38), (RESET_BITS, 2), (third, 70)]
    await line.gap(30)
    await line.on(3)
    fields, _ = sigrok(line.samples, TAG_FC)
    assert fields == (expected(data, 6, 1) + [('opcode', '00')]
                      + expected(data ^ 0xFFFFFFFF, 1, password=password)), fields


@cocotb.test(skip=oracle is None)
async def chip_t55xx_tag_negative(dut):
    """A field-on time of 40 clocks is no bit. The chip reports it and drops
    the rest of the command; sigrok finds one bit too few. Commands with the
    shortest gaps (10 and 8) and longest times are read after it."""
    spi, line, rx = await start_tag(dut)
    await line.on(70)
    await line.gap(30)
    for clocks in (54, 24, 40, 24, 54):
        await line.on(clocks)
        await line.gap(24)
    await line.on(80)
    good = [1, 0, 0, 1, 1, 0]                    # direct access to block 6
    await line.command(good, start_gap=10, gap=8, zero=16, one=48)
    await line.command(good, start_gap=50, gap=30, zero=31, one=63)
    got = await rx.commands([0, 6, 6])
    assert got == [([], ERROR | 2), (good, 6), (good, 6)], got
    fields, _ = sigrok(line.samples, TAG_FC)
    assert fields == [], fields                  # no legal length for sigrok
