"""Wiegand reader and controller through the Tiny Tapeout pins (sealed list
#22), at 100 times the nominal rate (1 bit per 10 us instead of per 1 ms).

Engine 0 is the card reader (uo_out[0] DATA0, uo_out[1] DATA1), engine 1 the
controller (ui_in[0] and ui_in[1]). The formats are the open 26-bit card
format (even parity over the first 12 data bits, odd parity over the last
12) and its 34-bit version. The timing limits are those of the SIA access
control standard: pulses of 20 to 100 us, intervals of 200 us to 20 ms."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, Lock

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'wiegand'
FOLDER = os.path.join(ROOT, 'programs', 'wiegand')
SPEEDUP = 100
READER_DIV = 0x300          # 20 us nominal: 0.2 us, 12 clocks
CONTROLLER_DIV = 0x180      # 10 us nominal: 0.1 us, 6 clocks
STEP = 4                    # clocks per sample
US = CLOCK_HZ / STEP / SPEEDUP / 1e6    # samples per nominal us


def bits_of(value, n):
    return [(value >> (n - 1 - i)) & 1 for i in range(n)]


def card_words(half, value):
    """Host words of a frame with two parities over 2 * half data bits."""
    return [0x100 | 2 * (half - 1), value << (32 - 2 * half)]


def card_bits(half, value):
    data = bits_of(value, 2 * half)
    return ([sum(data[:half]) % 2] + data + [1 - sum(data[half:]) % 2])


def raw_words(n, value):
    return [2 * (n - 1), value << (32 - n)]


class Bench:
    async def start(self, dut, loop=True):
        self.dut, self.loop, self.lines, self.samples = dut, loop, 3, []
        self.spi = spi = await reset(dut)
        lock, xfer = Lock(), spi.xfer

        async def one_at_a_time(out):   # two tasks share the SPI host
            async with lock:
                return await xfer(out)
        spi.xfer = one_at_a_time
        spi._pin(0, 1)
        spi._pin(1, 1)
        base = 0
        for e, (name, div) in enumerate([('reader', READER_DIV),
                                         ('controller', CONTROLLER_DIV)]):
            prog = asm.assemble_file(
                os.path.join(FOLDER, 'wiegand_%s.cham' % name), base=base)[0]
            base += len(prog.words)
            await spi.write(prog.base, prog.words)
            await spi.write(host.engine_addr(e, host.CFG0),
                            host.cfg_words(prog.config(), div, out_right=e == 1,
                                           in_right=False))
        for e in (0, 1):
            await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
        await ClockCycles(dut.clk, 100)
        self.task = cocotb.start_soon(self._run())
        return self

    async def _run(self):
        while True:
            await ClockCycles(self.dut.clk, STEP, rising=False)
            v = int(self.dut.uo_out.value) & 3
            self.samples.append(v)
            v = v if self.loop else self.lines
            self.spi._pin(0, v & 1)
            self.spi._pin(1, v >> 1)

    async def send(self, words):
        while (await self.spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3:
            pass
        await self.spi.write(host.engine_addr(0, host.TX_FIFO), words)

    async def received(self):
        """The controller's next frame: (bits, error)."""
        words = []
        for _ in range(100):
            level = (await self.spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2 & 3
            if level:
                words += await self.spi.read(host.engine_addr(1, host.RX_FIFO))
                if len(words) == 3:
                    break
        assert len(words) == 3, 'the controller reported nothing'
        n = words[2] & 0x7F
        bits = bits_of(words[0], 32) + bits_of(words[1], n - 32) if n >= 32 \
            else bits_of(words[1], n)
        return bits, words[2] >> 15 & 1


def check_timing(samples, frames):
    """Pulse width, interval and the gap between frames on both lines.
    Returns the bits by the falling edges alone."""
    falls = []
    for k in range(1, len(samples)):
        for line in (0, 1):
            if samples[k - 1] >> line & 1 and not samples[k] >> line & 1:
                end = k
                while not samples[end] >> line & 1:
                    end += 1
                width = (end - k) / US
                assert 57 <= width <= 63, 'pulse of %.1f us' % width
                assert samples[k] == 3 - (1 << line), 'both lines low'
                falls.append((k, line))
    assert len(falls) == sum(len(f) for f in frames), len(falls)
    n = 0
    for f in frames:
        part = falls[n:n + len(f)]
        assert [line for _, line in part] == f
        for (a, _), (b, _) in zip(part, part[1:]):
            assert abs((b - a) / US - 1000) < 8, (b - a) / US
        n += len(f)
        if n < len(falls):
            gap = (falls[n][0] - part[-1][0]) / US
            assert gap >= 30_000, 'only %.0f us between frames' % gap


def sigrok(samples):
    """The decoder's stream states, without the idle ones."""
    out = oracle.decode(SIGROK_ID, samples, CLOCK_HZ / STEP / SPEEDUP,
                        {'d0': 0, 'd1': 1}, {'bitwidth_ms': 2}, annotations=True)
    return [texts[0] for _, _, (ann, texts) in out if ann == 1]


def text(bits):
    return '%d bits %s' % (len(bits), ''.join(map(str, bits)))


async def exchange(dut, frames):
    """Send (words, bits) frames back to back, check every judge."""
    b = await Bench().start(dut)

    async def feed():
        for words, _ in frames:
            await b.send(words)
    sender = cocotb.start_soon(feed())
    for _, bits in frames:
        assert await b.received() == (bits, 0)
    await sender
    await ClockCycles(dut.clk, round(3 * 1000 * US * STEP))
    b.task.cancel()
    check_timing(b.samples, [bits for _, bits in frames])
    assert sigrok(b.samples) == [text(bits) for _, bits in frames]
    return b


@cocotb.test(skip=oracle is None)
async def chip_wiegand_26(dut):
    """Two 26-bit cards queued together: facility 118, card 1603, and a
    seeded random one."""
    rng = random.Random(26)
    cards = [118 << 16 | 1603, rng.getrandbits(24)]
    await exchange(dut, [(card_words(12, c), card_bits(12, c)) for c in cards])


@cocotb.test(skip=oracle is None)
async def chip_wiegand_34_and_keys(dut):
    """A 34-bit card between two key codes of 4 and 8 bits, sent raw."""
    card = random.Random(34).getrandbits(32)
    await exchange(dut, [(raw_words(4, 0b1011), [1, 0, 1, 1]),
                         (card_words(16, card), card_bits(16, card)),
                         (raw_words(8, 0xB4), bits_of(0xB4, 8))])


@cocotb.test()
async def chip_wiegand_controller_limits(dut):
    """The controller alone at the ends of the timing range: 20 us and
    100 us pulses, 200 us and 20 ms intervals. Then both lines low at once,
    a line stuck low, and a good frame after them."""
    b = await Bench().start(dut, loop=False)

    async def hold(lines, us):
        b.lines = lines
        await ClockCycles(dut.clk, round(us * US * STEP))

    async def send(bits, low, interval):
        for bit in bits:
            await hold(1 if bit else 2, low)
            await hold(3, interval - low)

    fast = bits_of(0b1_1010_0101_1100_0111_0010_1101_0001_1010, 33)
    cocotb.start_soon(send(fast, 20, 200))
    assert await b.received() == (fast, 0)
    slow = [0, 1, 1]
    cocotb.start_soon(send(slow, 100, 20_000))
    assert await b.received() == (slow, 0)

    async def clash():
        await send([1, 0], 50, 1000)
        await hold(0, 50)
        await hold(3, 1000)
    cocotb.start_soon(clash())
    bits, error = await b.received()
    assert error == 1 and len(bits) == 3 and bits[:2] == [1, 0]

    async def stuck():
        await hold(2, 30_000)
        await hold(3, 1000)
    cocotb.start_soon(stuck())
    assert (await b.received())[1] == 1
    cocotb.start_soon(send([1, 1, 0, 1], 50, 1000))
    assert await b.received() == ([1, 1, 0, 1], 0)


def parity_ok(bits):
    """The host's check of a 26-bit frame."""
    return (len(bits) == 26 and sum(bits[:13]) % 2 == 0 and sum(bits[13:]) % 2 == 1)


@cocotb.test(skip=oracle is None)
async def chip_wiegand_negative(dut):
    """Corrupted recordings of a 26-bit card: a pulse moved to the other line
    must change the decoded bits and break the parity, and a pulse on both
    lines must be an invalid state."""
    card = 0x5A_C3F1
    good = card_bits(12, card)
    b = await exchange(dut, [(card_words(12, card), good)])
    assert parity_ok(good)
    falls = [k for k in range(1, len(b.samples))
             if b.samples[k - 1] == 3 and b.samples[k] != 3]
    k = falls[7]
    swapped, both = list(b.samples), list(b.samples)
    while b.samples[k] != 3:
        swapped[k] = 3 - b.samples[k]
        both[k] = 0
        k += 1
    got = sigrok(swapped)
    assert len(got) == 1 and got != [text(good)], got
    bits = [int(c) for c in got[0].split()[2]]
    assert [i for i in range(26) if bits[i] != good[i]] == [7]
    assert not parity_ok(bits)
    assert 'invalid' in sigrok(both)
