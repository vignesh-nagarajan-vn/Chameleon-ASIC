"""PJDL v5.0 sender and receiver through the Tiny Tapeout pins (sealed list
#28). The sender (engine 1) is on uio[0], the receiver (engine 2) on uio[1].
The test bench is the bus with its pull-down and fails if two sides drive it
at once. The node models are written from the PJDL v5.0 specification.

One test runs at the real rate of mode 4 (26 us per data bit). The others run
FAST times faster: the engine divider and the rate given to sigrok change by
the same factor. All times below are in us of the real rate."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'pjdl'
SEND, RECV = 1, 2
RECV_BASE = 0x100
FAST = 16.25                      # mode 4 with DIV 1.5
# mode: (data bit, padding bit, latency) in us, from the specification.
MODES = {1: (44, 110, 13), 4: (26, 65, 5)}
SENT, NO_ANSWER = 0x200, 0x100
END, WANTS_ANSWER, LOST, GAVE_UP = 0x200, 0x201, 0x202, 0x203
ACK = 6


class Bus:
    """One sample per clock. `models` maps a model's name to the level it
    drives. An open line reads 0."""

    def __init__(self, dut, fast, mode):
        self.dut, self.fast = dut, fast
        self.us = 60 / fast               # clocks per us
        self.bit, self.pad, self.latency = MODES[mode]
        self.mode = mode
        self.models, self.line = {}, 0
        self.samples, self.oe = [], []
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        while True:
            await FallingEdge(self.dut.clk)
            out, oe = int(self.dut.uio_out.value), int(self.dut.uio_oe.value) & 3
            on = [out >> k & 1 for k in range(2) if oe >> k & 1]
            on += list(self.models.values())
            assert len(on) <= 1, 'two nodes drive the bus'
            self.line = on[0] if on else 0
            self.dut.uio_in.value = 3 * self.line
            self.samples.append(self.line)
            self.oe.append(oe)

    async def wait_us(self, us):
        await ClockCycles(self.dut.clk, round(us * self.us), rising=False)

    async def until(self, level, us):
        """Wait for a level. Returns the time, or None after `us`."""
        n = 0
        while self.line != level:
            if n >= us * self.us:
                return None
            await FallingEdge(self.dut.clk)
            n += 1
        return n / self.us

    async def drive(self, name, shape):
        """Drive (level, us) pairs, then let go. Times do not add up errors."""
        at, done = 0.0, 0
        for level, us in shape:
            self.models[name] = level
            at += us * self.us
            await ClockCycles(self.dut.clk, round(at) - done, rising=False)
            done = round(at)
        del self.models[name]

    def runs(self, begin=0, end=None):
        """(level, length in us) of every run of equal samples."""
        s = self.samples[begin:end]
        out, last = [], 0
        for k in range(1, len(s) + 1):
            if k == len(s) or s[k] != s[k - 1]:
                out.append((s[k - 1], (k - last) / self.us))
                last = k
        return out


def shape(data, bit, pad, init=3, preamble=0):
    """The (level, us) pairs of a frame."""
    out = [(1, preamble)] if preamble else []
    out += [(1, pad), (0, bit)] * init
    for byte in data:
        out += [(1, pad), (0, bit)] + [(byte >> k & 1, bit) for k in range(8)]
    return out


async def start(dut, mode=4, fast=FAST, send=True, receive=True):
    spi = await reset(dut)
    folder = os.path.join(ROOT, 'programs', 'pjdl')
    pin = host.src_engine(RECV, 0)
    await spi.write(host.xbar_bidir_addr(1), [host.route(pin, pin)])
    await spi.write(host.xbar_in_addr(SEND), [host.input_selects([host.in_pin_uio(0)])])
    await spi.write(host.xbar_in_addr(RECV), [host.input_selects([host.in_pin_uio(1)])])
    div = round(MODES[mode][0] / 16 * 60 / 4 / fast * 256)
    for engine, name, base in ((SEND, 'send', 0), (RECV, 'receive', RECV_BASE)):
        if not (send if engine == SEND else receive):
            continue
        prog = asm.assemble_file(os.path.join(folder, 'pjdl_%s.cham' % name), base=base)[0]
        await spi.write(prog.base, prog.words)
        await spi.write(host.engine_addr(engine, host.CFG0),
                        host.cfg_words(prog.config(), div, autopull=engine == SEND))
        await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])
    bus = Bus(dut, fast, mode)
    await bus.wait_us(100)         # the engines reach their first wait
    return spi, bus


def sender_words(bus, data, answer=False, slack=5, preamble=0, polls=None):
    """The TX words of pjdl_send. `slack` is the small random time (us)."""
    tick = bus.bit / 16
    quiet = bus.pad + 9 * bus.bit + bus.latency + slack
    # Response timeout: 20 us per byte and the latency, in polls of 1 bit.
    if polls is None:
        polls = -(-(20 * len(data) + bus.latency) // bus.bit) if answer else 0
    words = [int(quiet / tick + 1) | round(preamble / tick) << 16,
             len(data) - 1 | int(polls) << 16]
    padded = list(data) + [0] * (-len(data) % 4)
    return words + [int.from_bytes(bytes(padded[k:k + 4]), 'little')
                    for k in range(0, len(padded), 4)]


async def push(spi, engine, words):
    todo = list(words)
    while todo:
        level = (await spi.read(host.engine_addr(engine, host.FIFO_STATUS)))[0] & 3
        if level < 2:
            await spi.write(host.engine_addr(engine, host.TX_FIFO), todo[:2 - level])
            todo = todo[2 - level:]


async def pop(spi, engine, tries=60):
    for _ in range(tries):
        if (await spi.read(host.engine_addr(engine, host.FIFO_STATUS)))[0] >> 2 & 3:
            return (await spi.read(host.engine_addr(engine, host.RX_FIFO)))[0]
    raise AssertionError('no RX word')


async def pop_frame(spi, engine=RECV):
    got = []
    for _ in range(60):
        n = (await spi.read(host.engine_addr(engine, host.FIFO_STATUS)))[0] >> 2 & 3
        if n:
            got += await spi.read(host.engine_addr(engine, host.RX_FIFO), n)
            if got[-1] >= 0x100:
                return got
    raise AssertionError('no end of frame: %r' % got)


def frames(bus, begin=0):
    """The frames sigrok reads: lists of bytes with INIT and WAIT markers."""
    s = bus.samples[max(begin - 2, 0):] + [0] * int(1200 * bus.us)    # idle ends a frame
    out = oracle.decode(SIGROK_ID, s, CLOCK_HZ / 60e6 * 1e6 * bus.us,
                        {'data': 0}, {'mode': bus.mode})
    return [d[1] for _, _, d in out if d[0] == 'FRAME_DATA']


def check_edges(bus, runs, waveform):
    """Every edge against the specification's bit times, to one slot of the
    divider."""
    want = []                             # merge equal levels
    for level, us in waveform:
        if want and want[-1][0] == level:
            want[-1][1] += us
        else:
            want.append([level, us])
    slack = 5 / bus.us
    for k, ((level, us), (wl, wus)) in enumerate(zip(runs, want)):
        last = k == len(want) - 1 and level == 0
        assert level == wl and (us >= wus - slack if last else abs(us - wus) <= slack), \
            (k, level, us, wus)
    assert len(runs) >= len(want)


def check_frame(bus, begin, data, preamble=0):
    """The carrier sense time and every edge of a frame that follows the
    sample `begin`."""
    runs = bus.runs(begin)
    assert runs[0][0] == 0 and runs[0][1] >= bus.pad + 9 * bus.bit + bus.latency, runs[0]
    check_edges(bus, runs[1:], shape(data, bus.bit, bus.pad, preamble=preamble))


@cocotb.test(skip=oracle is None)
async def chip_pjdl_real_rate(dut):
    """Sender and receiver engines in mode 4 at the real rate, with the
    synchronous response."""
    spi, bus = await start(dut, fast=1)
    # A longer timeout than one byte needs: the host answers over SPI.
    await push(spi, SEND, sender_words(bus, [0xA6], polls=8))
    assert await pop(spi, RECV, 400) == 0xA6
    await push(spi, RECV, [ACK])
    assert await pop(spi, RECV) == WANTS_ANSWER
    assert await pop(spi, SEND) == ACK
    await bus.wait_us(20)
    bus.task.cancel()
    assert frames(bus) == [['INIT', 0xA6, 'WAIT', ACK]]
    check_frame(bus, 0, [0xA6])
    # The answer starts within the latency after the sender's last pulse.
    first = next(k for k, oe in enumerate(bus.oe) if oe & 2)
    fall = next(k for k in range(first, 0, -1) if not bus.samples[k] and bus.samples[k - 1])
    assert 0 < (first - fall) / bus.us <= bus.latency, (first - fall) / bus.us


async def receiver_model(bus, answer=None, wait=None):
    """A node that reads a frame with the specification's tolerances and
    answers right after the latency. Returns the bytes."""
    low, high = (-3, 10) if bus.mode == 4 else (-5, 17)

    async def pad(limit):
        if await bus.until(1, limit) is None:
            return False
        length = await bus.until(0, bus.pad + 20)
        if length is None or not low <= length - bus.pad <= high:
            return False
        await bus.wait_us(bus.bit / 2)
        assert bus.line == 0, 'the bit after a pad is high'
        return True

    data = []
    for _ in range(3):
        assert await pad(3000), 'frame initializer'
    while True:
        await bus.wait_us(bus.bit / 2 - 1)
        if not await pad(10):
            break
        value = 0
        for k in range(8):
            await bus.wait_us(bus.bit)
            value |= bus.line << k
        data.append(value)
        if value >> 7:                    # no edge between bit 7 and the pad
            await bus.wait_us(bus.bit / 2)
            length = 0
            length = await bus.until(0, bus.pad + 20)
            if length is None or length < bus.pad + low:
                break
            raise AssertionError('use bytes below 0x80 but for the last')
    if answer is not None:
        for _ in range(wait):
            assert await bus.until(1, 60) is not None, 'the bus went free'
            high = await bus.until(0, 30)
        assert high is not None and abs(high - bus.bit / 4) < 3, high
        await bus.wait_us(bus.latency)
        await bus.drive('node', shape([answer], bus.bit, bus.pad, init=1))
    return data


@cocotb.test(skip=oracle is None)
async def chip_pjdl_send(dut):
    """Frames from the sender engine: queued together, on a busy bus, with a
    preamble, answered and not answered, in modes 4 and 1."""
    rng = random.Random(28)
    for mode in (4, 1):
        spi, bus = await start(dut, mode=mode, fast=FAST, receive=False)
        # Another node talks when the first frame is queued.
        node = cocotb.start_soon(bus.drive('node', shape([0x00, 0x91], bus.bit, bus.pad)))
        first = [rng.randrange(256) for _ in range(5)]
        second = [0xFF]
        words = sender_words(bus, first) + sender_words(bus, second)
        sending = cocotb.start_soon(push(spi, SEND, words))
        await node
        busy = len(bus.samples)
        await sending
        assert [await pop(spi, SEND), await pop(spi, SEND)] == [SENT, SENT]
        got = frames(bus)
        assert got == [['INIT', 0x00, 0x91], ['INIT'] + first, ['INIT'] + second], got
        check_frame(bus, busy + 1, first)
        # The gap to the second frame is a byte, the latency and more.
        gaps = [us for level, us in bus.runs(busy) if level == 0 and us > 9 * bus.bit]
        assert len(gaps) >= 2 and min(gaps[:2]) >= bus.pad + 9 * bus.bit + bus.latency, gaps
        if mode == 1:
            bus.task.cancel()
            break

        # Answered at the third look, then never answered.
        begin = len(bus.samples)
        data = [rng.randrange(128) for _ in range(3)]
        node = cocotb.start_soon(receiver_model(bus, ACK, 3))
        await push(spi, SEND, sender_words(bus, data, answer=True))
        assert await pop(spi, SEND) == ACK
        assert await node == data
        assert frames(bus, begin) == [['INIT'] + data + ['WAIT', ACK]]
        begin = len(bus.samples)
        await push(spi, SEND, sender_words(bus, data, answer=True))
        assert await pop(spi, SEND) == NO_ANSWER
        pulses = [us for level, us in bus.runs(begin) if level and us < bus.bit / 2]
        assert len(pulses) * bus.bit >= 20 * len(data) + bus.latency, len(pulses)
        assert all(abs(us - bus.bit / 4) < 2 for us in pulses), pulses
        # A preamble of two padding bits joins the first pad.
        begin = len(bus.samples)
        await push(spi, SEND, sender_words(bus, [0x5A], preamble=2 * bus.pad))
        assert await pop(spi, SEND) == SENT
        bus.task.cancel()
        check_frame(bus, begin, [0x5A], preamble=2 * bus.pad)


@cocotb.test(skip=oracle is None)
async def chip_pjdl_receive(dut):
    """Frames to the receiver engine at the ends of the tolerances, with and
    without an answer, and with errors before good frames."""
    rng = random.Random(29)
    spi, bus = await start(dut, send=False)
    idle = 310
    for bit, pad, preamble in ((26, 65, 0), (25.7, 62.2, 0), (27, 74, 200), (26, 65, 6000 / 4)):
        data = [rng.randrange(256), rng.choice((0xFF, 0x00, 0x80))]
        begin = len(bus.samples)
        node = cocotb.start_soon(bus.drive('node', shape(data, bit, pad, preamble=preamble)))
        assert await pop_frame(spi) == data + [END]
        await node
        if (bit, pad, preamble) == (26, 65, 0):
            assert frames(bus, begin) == [['INIT'] + data]
        await bus.wait_us(idle)

    # The sender keeps the bus busy, then reads our answer.
    for answer, late in ((ACK, False), (0x95, True), (None, None)):
        data = [rng.randrange(256), rng.randrange(256)]
        begin = len(bus.samples)

        async def node():
            await bus.drive('node', shape(data, bus.bit, bus.pad))
            for _ in range(5 if answer is None else 80):
                await bus.wait_us(2)
                await bus.drive('node', [(1, bus.bit / 4), (0, 1)])
                rise = await bus.until(1, 2 * bus.latency)
                if rise is not None:
                    return rise + 1, len(bus.samples) - 1
            return None

        task = cocotb.start_soon(node())
        if late is False:                 # the answer waits in the FIFO
            await bus.wait_us(400)
            await push(spi, RECV, [answer])
        assert await pop_frame(spi) == data + [WANTS_ANSWER]
        if answer is None:                # the host never answers in time
            assert await task is None
            assert await pop(spi, RECV) == GAVE_UP
            await push(spi, RECV, [0x33])     # too late: must not go out later
        else:
            if late:
                await push(spi, RECV, [answer])
            rise, at = await task
            # The pins and the bench take 9 clocks at any rate: 2.4 us here
            # after scaling, 0.15 us in the test at the real rate.
            assert rise <= bus.latency + 9 / bus.us, rise
            await bus.wait_us(1.2 * (bus.pad * 2 + 10 * bus.bit))
            assert frames(bus, begin) == [['INIT'] + data + ['WAIT', answer]]
            check_edges(bus, bus.runs(at), shape([answer], bus.bit, bus.pad, init=1))
        await bus.wait_us(idle)

    # The answer that came too late is not sent for the next frame.
    data = [0x12]
    task = cocotb.start_soon(node())
    assert await pop_frame(spi) == data + [WANTS_ANSWER]
    assert await task is None, 'an old answer went out'
    assert await pop(spi, RECV) == GAVE_UP
    bus.task.cancel()


@cocotb.test(skip=oracle is None)
async def chip_pjdl_negative(dut):
    """Broken frames are reported by the receiver and by sigrok, and the next
    good frame arrives."""
    spi, bus = await start(dut, send=False)
    good = [0x3C, 0x41]

    async def frame(waveform):
        begin = len(bus.samples)
        await bus.drive('node', waveform)
        await bus.wait_us(60)
        n = (await spi.read(host.engine_addr(RECV, host.FIFO_STATUS)))[0] >> 2 & 3
        got = await spi.read(host.engine_addr(RECV, host.RX_FIFO), n) if n else []
        seen = frames(bus, begin)
        await bus.wait_us(250)
        return got, seen

    one = shape(good[:1], bus.bit, bus.pad)
    assert await frame(one) == ([0x3C, END], [['INIT', 0x3C]])
    # The bit after the byte's pad is high: no synchronization.
    bad = list(one)
    bad[7] = (1, bus.bit)
    got, seen = await frame(bad)
    assert got == [LOST] and ['INIT', 0x3C] not in seen, (got, seen)
    # A pad of 90 us in the frame initializer is no frame.
    bad = list(one)
    bad[2] = (1, 90)
    got, seen = await frame(bad)
    assert got == [] and ['INIT', 0x3C] not in seen, (got, seen)
    # A data bit flipped on the wire gives another byte, on both sides.
    bad = list(one)
    bad[8 + 3] = (0, bus.bit)
    assert await frame(bad) == ([0x3C ^ 8, END], [['INIT', 0x3C ^ 8]])
    assert await frame(one) == ([0x3C, END], [['INIT', 0x3C]])
    bus.task.cancel()
