"""DMX512-A controller and receiver through the Tiny Tapeout pins (sealed list
#13, ANSI E1.11), at the standard's 250 kbit/s.

The controller runs on engine 0 (uo_out[0]), the receiver on engine 1
(ui_in[0]). The receiver's line comes from this file, never from the chip."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'dmx512'
FOLDER = os.path.join(ROOT, 'programs', 'dmx512')
DIV = 0xF00                          # one tick is 1 us
US = CLOCK_HZ / 1e6                  # clocks
STEP = 8                             # clocks per sample
BREAK, MAB, START, DATA, WARN, ERROR = 0, 1, 4, 5, 9, 10   # sigrok's rows


async def load(spi, engine, name, base):
    prog = asm.assemble_file(os.path.join(FOLDER, name), base=base)[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(engine, host.CFG0), host.cfg_words(prog.config(), DIV))
    await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])


async def record(dut, samples):
    while True:
        await ClockCycles(dut.clk, STEP, rising=False)
        samples.append(int(dut.uo_out.value) & 1)


def tx_words(data):
    padded = list(data) + [0xEE] * (-len(data) % 4)     # the pad must not appear
    return [len(data)] + [int.from_bytes(bytes(padded[k:k + 4]), 'little')
                          for k in range(0, len(padded), 4)]


async def feed(spi, words):
    words = list(words)
    while words:
        room = 2 - ((await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3)
        if room:
            await spi.write(host.engine_addr(0, host.TX_FIFO), words[:room])
            words = words[room:]


def sigrok(samples):
    """Annotations of sigrok's dmx512 on its uart decoder. The decoder gets
    the sample rate too, so that it checks the length of the break."""
    import sigrokdecode as srd
    lower = oracle.decode('uart', samples, CLOCK_HZ / STEP, {'rx': 0},
                          {'baudrate': 250_000, 'stop_bits': 2.0})
    cls = oracle.get_decoder(SIGROK_ID)
    dec, out = cls(), []
    dec.options = {o['id']: o['default'] for o in cls.options}
    dec.add_callback(srd.OUTPUT_ANN, None, lambda s, e, d: out.append((s, e, d)))
    dec.reset()
    dec.metadata(srd.SRD_CONF_SAMPLERATE, CLOCK_HZ / STEP)
    dec.start()
    for item in lower:
        dec.decode(*item)
    return out


def packets(anns):
    """The bytes after each break. Slot numbers must count up from 1."""
    out = []
    for _, _, (row, texts) in anns:
        if row == BREAK:
            out.append([])
        elif row == START:
            assert texts[0].startswith('STARTCODE ') and not out[-1]
            out[-1].append(int(texts[-1]))
        elif row == DATA:
            assert texts[0].startswith('DATABYTE %d:' % len(out[-1])), texts[0]
            out[-1].append(int(texts[-1]))
    return out


def problems(anns):
    return [d[1][0] for _, _, d in anns if d[0] in (WARN, ERROR)]


def edges(samples):
    """(time in us, new level) of every edge."""
    return [(k * STEP / US, samples[k]) for k in range(1, len(samples))
            if samples[k] != samples[k - 1]]


def check_timing(samples, sent):
    """Limits of E1.11 for a transmitter, from general knowledge: break at least 92 us, mark after break at
    least 12 us, break to break at least 1204 us, bit 3.92 to 4.08 us, two
    stop bits. Every bit is checked in its middle from the start bit."""
    e = edges(samples)
    breaks = [k for k in range(len(e) - 1) if e[k][1] == 0 and e[k + 1][0] - e[k][0] > 80]
    assert len(breaks) == len(sent), len(breaks)
    for k, data in zip(breaks, sent):
        assert e[k + 1][0] - e[k][0] >= 92 and e[k + 2][0] - e[k + 1][0] >= 12
        t = e[k + 2][0]
        for n, byte in enumerate(data):
            assert (t, 0) in e, 'a start bit is late'
            bits = [samples[round((t + 4 * (i + 0.5)) * US / STEP)] for i in range(11)]
            assert bits == [0] + [byte >> i & 1 for i in range(8)] + [1, 1], (byte, bits)
            if n < len(data) - 1:
                t = min(x for x, v in e if v == 0 and x > t + 43)
    for a, b in zip(breaks, breaks[1:]):
        assert e[b][0] - e[a][0] >= 1204, e[b][0] - e[a][0]


@cocotb.test(skip=oracle is None)
async def chip_dmx512_send(dut):
    """Two packets queued together: a short one, then 29 slots with another
    start code. Slots inside a packet follow each other without a gap."""
    rng = random.Random(512)
    spi = await reset(dut)
    await load(spi, 0, 'dmx512_tx.cham', 0)
    samples = []
    cocotb.start_soon(record(dut, samples))
    sent = [[0x00, 255, 0, 1, 128, 0x55],
            [0x17] + [rng.randrange(256) for _ in range(29)]]
    await feed(spi, tx_words(sent[0]) + [0] + tx_words(sent[1]))    # 0: no packet
    await ClockCycles(dut.clk, round(8 * 44 * US + 60 * US))
    assert (await spi.read(host.global_addr(host.G_HOST_STATUS)))[0] == 0, 'TX_DROP'
    anns = sigrok(samples)
    assert packets(anns) == sent
    assert problems(anns) == [], problems(anns)
    check_timing(samples, sent)
    # No gap: the last start bit is exactly 29 slots after the first one.
    first = [s for s, _, d in anns if d[0] == START][1]
    last = [s for s, _, d in anns if d[0] == DATA][-1]
    assert abs((last - first) * STEP / US - 29 * 44) < 1


class Line:
    """A DMX512 controller for the receiver under test."""

    def __init__(self, dut, spi):
        self.dut, self.spi, self.got = dut, spi, []

    async def level(self, v, us):
        self.spi._pin(0, v)
        await ClockCycles(self.dut.clk, round(us * US))

    async def packet(self, data, brk, mab, bit=4.0, gap=0.0, bad_stop=None):
        await self.level(0, brk)
        await self.level(1, mab)
        for k, byte in enumerate(data):
            for v in [0] + [byte >> i & 1 for i in range(8)]:
                await self.level(v, bit)
            await self.level(int(k != bad_stop), bit)
            await self.level(1, bit + gap)

    async def drain(self):
        while True:
            level = ((await self.spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2) & 3
            if level:
                self.got += await self.spi.read(host.engine_addr(1, host.RX_FIFO), level)


async def receiver(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    await load(spi, 1, 'dmx512_rx.cham', 0x80)
    await spi.write(host.xbar_in_addr(1), [host.input_selects([host.in_pin_ui(0)])])
    line = Line(dut, spi)
    line.reader = cocotb.start_soon(line.drain())
    return line


def rx_words(data):
    return [b | k << 9 for k, b in enumerate(data)]


@cocotb.test()
async def chip_dmx512_receive(dut):
    """The limits of E1.11 for a receiver: break 88 us, mark after break
    8 us, both ends of the bit time, slots with and without a gap."""
    rng = random.Random(88)
    line = await receiver(dut)
    want = []
    for brk, mab, bit, gap in ((88, 8, 3.92, 0), (92, 12, 4.08, 0), (176, 60, 4.0, 7.3)):
        data = [0] + [rng.randrange(256) for _ in range(4)] + [0, 255]
        await line.packet(data, brk, mab, bit, gap)
        want += rx_words(data)
    await ClockCycles(dut.clk, 3000)
    assert line.got == want, [hex(w) for w in line.got]


@cocotb.test(skip=oracle is None)
async def chip_dmx512_negative(dut):
    """Receiver: a low of 80 us is no break, a stop bit at 0 is reported and
    ends the packet, and the next packet is read again. Sender's waveform:
    sigrok reports a flipped stop bit and a break cut to 80 us."""
    line = await receiver(dut)
    await line.packet([0, 0x11], 80, 12)
    await line.packet([0, 0xA5, 0x3C, 0x77], 100, 12, bad_stop=2)
    await line.packet([0, 0x42], 100, 12)
    await line.packet([0, 0x00, 0x66], 100, 12, bad_stop=1)
    await ClockCycles(dut.clk, 3000)
    want = (rx_words([0, 0xA5]) + [0x3C | 1 << 8 | 2 << 9] + rx_words([0, 0x42])
            + rx_words([0]) + [1 << 8 | 1 << 9])
    assert line.got == want, [hex(w) for w in line.got]

    line.reader.cancel()
    line.spi._pin(7, 1)
    line.spi._pin(6, 0)
    await ClockCycles(dut.clk, 12)
    await load(line.spi, 0, 'dmx512_tx.cham', 0)
    samples = []
    recorder = cocotb.start_soon(record(dut, samples))
    await line.spi.write(host.engine_addr(0, host.TX_FIFO), tx_words([0, 0x99, 0x0F]))
    await ClockCycles(dut.clk, round(400 * US))
    recorder.cancel()
    anns = sigrok(samples)
    assert packets(anns) == [[0, 0x99, 0x0F]] and problems(anns) == []
    start = next(s for s, _, d in anns if d[0] == DATA)
    bad = list(samples)
    stop = start + round(9 * 4 * US / STEP)
    bad[stop:stop + round(4 * US / STEP)] = [0] * round(4 * US / STEP)
    assert 'Invalid frame' in problems(sigrok(bad))
    fall = samples.index(0, samples.index(1))
    short = samples[:fall] + samples[fall + round(96 * US / STEP):]
    assert 'Short BREAK period' in problems(sigrok(short))
