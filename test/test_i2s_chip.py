"""I2S controller and target through the Tiny Tapeout pins (sealed list #11).

The listed sigrok decoder reads every word the chip sends. A second device
in this file supplies the other direction, and the bus timing is checked on
the pins. Rules and limits: see Source in programs/i2s/README.md."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'i2s'
FOLDER = os.path.join(ROOT, 'programs', 'i2s')
SCK, WS, SD = 1, 2, 4
CHANNELS = {'sck': 0, 'ws': 1, 'sd': 2}


async def start(dut, name, div, **cfg):
    spi = await reset(dut)
    for k in range(5):
        spi._pin(k, 0)
    prog = asm.assemble_file(os.path.join(FOLDER, name + '.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), div, out_right=False,
                                   in_right=False, **cfg))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    return spi


def decoded(samples):
    """[(channel, value)] of every complete word, from sigrok."""
    out = oracle.decode(SIGROK_ID, samples, CLOCK_HZ, CHANNELS)
    assert all(d[0] == 'DATA' for _, _, d in out)
    return [tuple(d[1]) for _, _, d in out]


def warnings(samples):
    return [d[1][0] for _, _, d in oracle.decode(
        SIGROK_ID, samples, CLOCK_HZ, CHANNELS, annotations=True) if d[0] == 2]


def tagged(words):
    return [('LR'[k & 1], w) for k, w in enumerate(words)]


def edges(samples, mask, level):
    return [k for k in range(1, len(samples))
            if (samples[k] ^ samples[k - 1]) & mask
            and bool(samples[k] & mask) == level]


def check_bus(samples, period, bits):
    """Philips I2S timing: SCK runs without a gap, high and low times of at
    least 0.35 T, WS and SD change only with a falling SCK, and each WS half
    is `bits` SCK periods."""
    rises, falls = edges(samples, SCK, True), edges(samples, SCK, False)
    for a, b in zip(rises, rises[1:]):
        assert abs(b - a - period) <= 4.01, (b - a, period)
    assert abs((rises[-1] - rises[0]) / (len(rises) - 1) - period) < 0.1
    for a in rises[:-1]:
        fall = next(f for f in falls if f > a)
        rise = next(r for r in rises if r > a)
        assert min(fall - a, rise - fall) >= 0.35 * period
    fall_set = set(falls)
    for mask in (WS, SD):
        for level in (True, False):
            for k in edges(samples, mask, level):
                assert k < rises[0] or k in fall_set, 'WS or SD moved off a falling SCK'
    flips = sorted(edges(samples, WS, True) + edges(samples, WS, False))
    flips = [k for k in flips if k > rises[0]]
    for a, b in zip(flips, flips[1:]):
        assert sum(a < r <= b for r in rises) == bits


class Far:
    """The device at the other end of a controller: sends `words` on its own
    data line after each falling SCK, MSB first from the bit after WS moves.
    Runs on the recorded pins, one step per clock."""

    def __init__(self, words, bits):
        self.words, self.bits = list(words), bits
        self.shift, self.left, self.ws, self.begun = 0, 0, None, False
        self.new_word = False

    def step(self, prev, cur):
        """The level of the line after this clock, or None for no change."""
        if not prev & SCK and cur & SCK:            # rising: latch WS
            ws = bool(cur & WS)
            if self.ws is not None and ws != self.ws and (self.begun or not ws):
                self.new_word = self.begun = True
            self.ws = ws
        if prev & SCK and not cur & SCK:            # falling: next bit
            if self.new_word:
                self.new_word = False
                self.shift, self.left = (self.words.pop(0) if self.words else 0), self.bits
            if self.left:
                self.left -= 1
                return self.shift >> self.left & 1
            return 0
        return None


async def run_controller(dut, rate, bits, queued, gap_after=None):
    """Play `queued` ([left, right] pairs) at `rate` frames per second. The
    host writes one pair per WS period, and pauses for two frames before
    pair `gap_after`. Returns samples, words sent by the far end, RX words."""
    period = CLOCK_HZ / (rate * 2 * bits)
    div = round(period / 16 * 256)
    spi = await start(dut, 'i2s_controller', div, side_base=0, out_base=2)
    rnd = random.Random(bits)
    far_words = [rnd.getrandbits(bits) for _ in range(2 * len(queued) + 8)]
    far = Far(far_words, bits)
    samples = []

    async def bus():
        while True:
            await FallingEdge(dut.clk)
            samples.append(int(dut.uo_out.value) & 7)
            if len(samples) > 1:
                level = far.step(samples[-2], samples[-1])
                if level is not None:
                    spi._pin(0, level)

    task = cocotb.start_soon(bus())
    received = []

    async def drain():
        # Only when the bus is slow enough for the 5 MHz host to do both.
        count = (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] >> 2 & 3
        if count:
            received.extend(await spi.read(host.engine_addr(0, host.RX_FIFO), count))

    def left_aligned(pair):
        return [w << (32 - bits) for w in pair]

    async def ws_edge(level):
        while True:
            await FallingEdge(dut.clk)
            if len(samples) > 1 and (samples[-1] ^ samples[-2]) & WS \
                    and bool(samples[-1] & WS) == level:
                return

    slow = rate <= 16_000
    await spi.write(host.engine_addr(0, host.TX_FIFO), [bits - 3])
    await spi.write(host.engine_addr(0, host.TX_FIFO), left_aligned(queued[0]))
    await ws_edge(False)                      # the lead-in ends, frame 0 begins
    # A pair takes the host 18 us. At 48 kHz it starts a frame ahead, when
    # the left word of frame n - 1 has just left the FIFO.
    for n, pair in enumerate(queued[1:], 1):
        if slow or n > 1:
            await ws_edge(slow)
        if n == gap_after:
            for _ in range(2):
                await ws_edge(slow)
        await ClockCycles(dut.clk, 40)
        if slow:                              # R of n - 2 and L of n - 1
            received.extend(await spi.read(host.engine_addr(0, host.RX_FIFO), min(n, 2)))
        await spi.write(host.engine_addr(0, host.TX_FIFO), left_aligned(pair))
    for _ in range(3):
        if slow:
            await ws_edge(True)
            await ClockCycles(dut.clk, 40)
            await drain()
        else:
            await ws_edge(False)
    await ClockCycles(dut.clk, 60)
    task.cancel()
    return samples, far_words, received, period


@cocotb.test(skip=oracle is None)
async def chip_i2s_controller(dut):
    """48 kHz, 16 bits, the common 1.536 MHz bit clock. The host pauses for
    two frames: silence, then left and right in their places again."""
    rnd = random.Random(11)
    pairs = [[0x8001, 0x7FFE], [0xFFFF, 0x0000]] + \
        [[rnd.getrandbits(16), rnd.getrandbits(16)] for _ in range(5)]
    samples, _, _, period = await run_controller(dut, 48_000, 16, pairs, gap_after=4)
    check_bus(samples, period, 16)
    got = decoded(samples)
    want = tagged(sum(pairs[:4] + [[0, 0]] * 2 + pairs[4:], []))
    assert got[:len(want)] == want, got
    assert all(w == 0 for _, w in got[len(want):])
    assert not warnings(samples)


@cocotb.test(skip=oracle is None)
async def chip_i2s_controller_duplex(dut):
    """12 kHz, 24 bits: both directions at once, every word compared."""
    rnd = random.Random(24)
    pairs = [[rnd.getrandbits(24), rnd.getrandbits(24)] for _ in range(4)]
    samples, far, received, period = await run_controller(dut, 12_000, 24, pairs)
    check_bus(samples, period, 24)
    want = tagged(sum(pairs, []))
    assert decoded(samples)[:len(want)] == want
    assert len(received) >= 8 and received == far[:len(received)], \
        ([hex(w) for w in received], [hex(w) for w in far])
    assert not warnings(samples)


async def run_target(dut, sck_hz, bits, sent, replies, hold=None, clocks=0):
    """An I2S controller in Python: `sent` words to the chip, left first.
    `replies[n]` is the pair the host queues for frame n, or None. Returns
    the bus as (SCK, WS, chip's SD) samples and the RX words. WS and SD move
    when SCK falls, or `hold` clocks after it rises. `clocks` is the length of
    the glitch filter on WS and SD."""
    spi = await start(dut, 'i2s_target', 0x100, out_base=0, in_base=2)
    if clocks:
        await spi.write(host.X_FILTER_UI, host.filter_words(
            {host.in_pin_ui(1): clocks, host.in_pin_ui(2): clocks}))
    half = CLOCK_HZ / sck_hz / 2
    samples, received = [], []
    delays = []
    state = {'fall': None}

    async def bus():
        while True:
            await FallingEdge(dut.clk)
            now = int(dut.uo_out.value) & 1
            if samples and (samples[-1] >> 2) != now and state['fall'] is not None:
                delays.append(len(samples) - state['fall'])
            samples.append((spi.ui & 3) | now << 2)

    async def host_side():
        """Queue each reply during the right word before its frame, then
        read what arrived."""
        for n, pair in enumerate(replies + [None, None]):
            while not state.get('right', -1) >= n:
                await ClockCycles(dut.clk, 4)
            # Waiting are R of frame n - 2 and L of n - 1. Read them first:
            # the next word comes half a frame later.
            await ClockCycles(dut.clk, 60)
            if n:
                received.extend(await spi.read(host.engine_addr(0, host.RX_FIFO), min(n, 2)))
            if pair is not None:
                await spi.write(host.engine_addr(0, host.TX_FIFO),
                                [w << (32 - bits) for w in pair])

    task = cocotb.start_soon(bus())
    host_task = cocotb.start_soon(host_side())
    # A partial left word and a whole right word first: the chip must wait
    # for the left word that follows.
    stream = [(0, 5, 0)] + [(1, bits, 0)]
    stream += [(k & 1, bits, w) for k, w in enumerate(sent)] + [(0, bits, 0), (1, bits, 0)]
    line = []
    for n, (ws, count, w) in enumerate(stream):
        for i in range(count):
            nxt = stream[n + 1][0] if n + 1 < len(stream) else ws
            line.append((ws if i < count - 1 else nxt, w >> (count - 1 - i) & 1, n))
    t = 0.0
    done = 0
    for k, (ws, sd, n) in enumerate(line):
        for level in (0, 1):
            spi._pin(0, level)
            if level == 0:
                state['fall'] = len(samples)
                state['right'] = (n - 1) // 2
            if level == 0 and hold is None:   # WS and SD move with SCK low
                spi._pin(1, ws)
                spi._pin(2, sd)
            elif level and hold is not None and k + 1 < len(line):
                await ClockCycles(dut.clk, hold)
                done += hold
                spi._pin(1, line[k + 1][0])
                spi._pin(2, line[k + 1][1])
            t += half
            await ClockCycles(dut.clk, round(t) - done)
            done = round(t)
    await host_task
    task.cancel()
    return samples, received, delays


@cocotb.test(skip=oracle is None)
async def chip_i2s_target(dut):
    """384 kHz SCK (12 kHz, 16 bits): receive and send, with one frame for
    which the host has no data."""
    rnd = random.Random(5)
    sent = [0x8000, 0x7FFF, 0x0001, 0xFFFE] + [rnd.getrandbits(16) for _ in range(6)]
    pairs = [[rnd.getrandbits(16) | 0x8000, rnd.getrandbits(16)] for _ in range(4)]
    replies = [pairs[0], pairs[1], None, pairs[2], pairs[3]]
    samples, received, _ = await run_target(dut, 384_000, 16, sent, replies)
    assert received[:len(sent)] == sent, [hex(w) for w in received]
    want = []
    for pair in replies:
        want += pair or [0, 0]
    # The first two words sigrok reports are the lead-in.
    got = decoded(samples)[2:]
    assert got[:len(want)] == tagged(want), got


@cocotb.test(skip=oracle is None)
async def chip_i2s_target_32(dut):
    """32-bit words at 1.024 MHz: the length comes from WS, not a setting."""
    rnd = random.Random(32)
    sent = [rnd.getrandbits(32) for _ in range(4)]
    pairs = [[rnd.getrandbits(32), rnd.getrandbits(32)] for _ in range(2)]
    samples, received, delays = await run_target(dut, 1_024_000, 32, sent, pairs)
    assert received[:4] == sent, [hex(w) for w in received]
    assert decoded(samples)[2:6] == tagged(sum(pairs, []))
    # Philips: SD is valid at most 0.8 T after the rising edge, 0.3 T after
    # the falling one, and it moves only after the falling edge.
    assert delays and 0 < min(delays) and max(delays) <= 0.3 * CLOCK_HZ / 1_024_000, delays


@cocotb.test(skip=oracle is None)
async def chip_i2s_target_rate(dut):
    """Receive at 1.536 MHz (48 kHz, 16 bits). The host only reads."""
    rnd = random.Random(48)
    sent = [rnd.getrandbits(16) for _ in range(10)]
    samples, received, _ = await run_target(dut, 1_536_000, 16, sent, [None] * 5)
    assert received[:10] == sent, [hex(w) for w in received]
    assert not any(w for _, w in decoded(samples)), 'sent data without a host word'


@cocotb.test(skip=oracle is None)
async def chip_i2s_negative(dut):
    """A flipped data bit changes exactly that word, and a lost SCK pulse
    gives sigrok's word length warning."""
    pairs = [[0x1234, 0xABCD], [0xDA5A, 0x00FF], [0x7001, 0x8EEE]]
    samples, _, _, period = await run_controller(dut, 48_000, 16, pairs)
    want = tagged(sum(pairs, []))
    assert decoded(samples)[:6] == want and not warnings(samples)

    falls, rises = edges(samples, SCK, False), edges(samples, SCK, True)
    left = [k for k in edges(samples, WS, False)][1]     # start of frame 1's LSB slot
    msb = next(f for f in falls if f > left)
    end = next(f for f in falls if f > msb)
    flipped = [s ^ SD if msb <= k < end else s for k, s in enumerate(samples)]
    got = decoded(flipped)
    assert got[:6] != want
    assert [k for k in range(6) if got[k] != want[k]] == [2]
    assert got[2] == ('L', 0x5A5A)

    rise = next(r for r in rises if r > msb)
    fall = next(f for f in falls if f > rise)
    lost = [s & ~SCK if rise <= k < fall else s for k, s in enumerate(samples)]
    assert warnings(lost), 'a 15-bit word was not reported'
    assert decoded(lost)[:6] != want
    try:
        check_bus(lost, period, 16)
    except AssertionError:
        return
    raise AssertionError('the timing check passed a missing clock')


@cocotb.test(skip=oracle is None)
async def chip_i2s_target_leading_edge(dut):
    """The specification also allows a sender whose data moves after the rising
    edge of SCK. The target works if WS and SD hold for 12 clocks (200 ns), or
    for 4 clocks (67 ns) with the glitch filter of 8 clocks on both. The third
    case shows that the filter is needed for that."""
    rng = random.Random(48)
    sent = [rng.getrandbits(16) for _ in range(6)]
    for hold, clocks, right in ((12, 0, True), (4, 8, True), (8, 0, False)):
        _, received, _ = await run_target(dut, 1_024_000, 16, sent, [None] * 3, hold, clocks)
        assert (received[:6] == sent) == right, (hold, clocks, [hex(w) for w in received])
