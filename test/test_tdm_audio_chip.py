"""TDM audio through the Tiny Tapeout pins (sealed list #15): the controller
against a codec model, and the target against a bit-banged controller. The
framing is the common DSP mode A: MSB first, data valid at the rising edge of
BCLK, FS high for the one bit clock before the first bit of slot 0."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'tdm_audio'
FOLDER = os.path.join(ROOT, 'programs', 'tdm_audio')
BCLK, FS = 1, 2


def program(name, frame_words):
    """Assemble and set the frame length, the operand at label `frame`."""
    prog = asm.assemble_file(os.path.join(FOLDER, name + '.cham'))[0]
    for at in range(len(prog.words)):
        if prog.base + at in (prog.labels['frame'], prog.labels['frame'] + 1) \
                and prog.words[at] >> 27 == 5:
            prog.words[at] = prog.words[at] & ~0xFFFF | (frame_words - 1)
            return prog
    raise AssertionError('no frame length')


def slots(words, bps):
    """Slot values of 32-bit host words."""
    return [(w >> s) & ((1 << bps) - 1) for w in words for s in range(32 - bps, -1, -bps)]


def decoded(samples, bit, bps):
    """sigrok's frames: a list of {slot: value}, slots from 0."""
    out = oracle.decode(SIGROK_ID, samples, CLOCK_HZ,
                        {'clock': 0, 'frame': 1, 'data': bit},
                        {'bps': bps}, annotations=True)
    frames = []
    for _, _, (ann, texts) in out:
        name, value = texts[0].split(': ')
        slot = int(name.split()[1]) - 1
        assert ann == (slot + 1) % 8
        if slot == 0:
            frames.append([])
        frames[-1].append(int(value, 16))
        assert len(frames[-1]) == slot + 1, 'slots out of order'
    return frames


def edges(samples, mask, rising):
    return [k for k in range(1, len(samples))
            if bool(samples[k] & mask) == rising and bool(samples[k - 1] & mask) != rising]


async def start(dut, engine, prog, div, **cfg):
    spi = await reset(dut)
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(engine, host.CFG0),
                    host.cfg_words(prog.config(), div, out_right=False, in_right=False, **cfg))
    return spi


async def exchange(spi, engine, queue, count):
    """Feed the TX FIFO and drain the RX FIFO until `count` words came."""
    got, queue, idle = [], list(queue), 0
    while len(got) < count:
        assert idle < 40, 'only %d words came' % len(got)
        idle += 1
        status = (await spi.read(host.engine_addr(engine, host.FIFO_STATUS)))[0]
        room, level = 2 - (status & 3), (status >> 2) & 3
        if room and queue:
            await spi.write(host.engine_addr(engine, host.TX_FIFO), queue[:room])
            queue = queue[room:]
        if level:
            got += await spi.read(host.engine_addr(engine, host.RX_FIFO), level)
            idle = 0
    return got


async def paced(dut, spi, engine, queue, count, rises):
    """Write two words and read two, each time two more words have passed on
    the line. A host does this from an interrupt on FS."""
    got, queue = [], list(queue)
    while len(got) < count:
        while rises[0] < 66 + 32 * len(got):
            await ClockCycles(dut.clk, 8)
        if queue:
            await spi.write(host.engine_addr(engine, host.TX_FIFO), queue[:2])
            queue = queue[2:]
        got += await spi.read(host.engine_addr(engine, host.RX_FIFO), 2)
    return got


async def controller(dut, bclk_hz, frame_words, tx, codec, count, pad=2, pace=False):
    """Run tdm_controller on engine 0 with a codec model on DIN that sends the
    words `codec`, changing DIN `pad` clocks after BCLK falls."""
    spi = await start(dut, 0, program('tdm_controller', frame_words),
                      round(CLOCK_HZ / (16 * bclk_hz) * 256),
                      out_base=2, in_base=3, side_base=0)
    bits = [(w >> (31 - k)) & 1 for w in codec for k in range(32)]
    samples, rises = [], [0]

    async def bus():
        """The codec: it sees FS at a rising edge and sends the first bit
        after the next falling edge."""
        last, synced, delay, value = 0, False, None, 0
        while True:
            await FallingEdge(dut.clk)
            pins = int(dut.uo_out.value) & 7
            if pins & BCLK and not last & BCLK:
                rises[0] += 1
                synced = synced or bool(pins & FS)
            if last & BCLK and not pins & BCLK and synced:
                delay, value = pad, bits.pop(0) if bits else 0
            if delay is not None:
                delay -= 1
                if delay < 0:
                    spi._pin(3, value)
                    delay = None
            last = pins
            samples.append(pins | (spi.ui & 8))

    await spi.write(host.engine_addr(0, host.TX_FIFO), tx[:2])
    task = cocotb.start_soon(bus())
    await ClockCycles(dut.clk, 10)
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    if pace:
        # The program took the first word at the start: fill the FIFO again.
        await spi.write(host.engine_addr(0, host.TX_FIFO), tx[2:3])
        got = await paced(dut, spi, 0, tx[3:], count, rises)
    else:
        got = await exchange(spi, 0, tx[2:], count)
    task.cancel()
    return got, samples


def check_clock(samples, bclk_hz, frame_bits):
    """BCLK runs without a gap, FS is one bit clock long once a frame, and
    DOUT and FS change only near the falling edge of BCLK."""
    up, down = edges(samples, BCLK, True), edges(samples, BCLK, False)
    period = CLOCK_HZ / bclk_hz
    assert all(abs(b - a - period) <= 5 for a, b in zip(up, up[1:])), 'BCLK gap or jitter'
    n = len(up) - 1
    assert abs((up[-1] - up[0]) / n / period - 1) < 2e-3
    assert all(abs(b - a - period / 2) <= 5 for a, b in zip(up, [d for d in down if d > up[0]]))
    marks = [k for k, u in enumerate(up) if samples[u] & FS]
    assert marks[0] == 0
    assert [b - a for a, b in zip(marks, marks[1:])] == [frame_bits] * (len(marks) - 1)
    falls = set(down)
    for k in range(up[0], len(samples)):
        if (samples[k] ^ samples[k - 1]) & 0b110:
            assert k in falls, 'DOUT or FS moved away from the falling edge'


@cocotb.test(skip=oracle is None)
async def chip_tdm_controller_8x16(dut):
    """Eight 16-bit slots at 8 kHz (BCLK 1.024 MHz), three random frames in
    each direction, streamed by the host without a gap."""
    rng = random.Random(15)
    tx = [rng.getrandbits(32) for _ in range(12)]
    codec = [rng.getrandbits(32) for _ in range(12)]
    got, samples = await controller(dut, 1_024_000, 4, tx, codec, 12, pace=True)
    assert got == codec
    want = [slots(tx[k:k + 4], 16) for k in (0, 4, 8)]
    assert decoded(samples, 2, 16)[:3] == want
    assert decoded(samples, 3, 16)[:3] == [slots(codec[k:k + 4], 16) for k in (0, 4, 8)]
    check_clock(samples, 1_024_000, 128)


@cocotb.test(skip=oracle is None)
async def chip_tdm_controller_underrun(dut):
    """Two 32-bit slots at 48 kHz (BCLK 3.072 MHz). The host stops after three
    words: the missing slots are 0 and BCLK and FS go on. A word sent later
    goes into the next slot."""
    rng = random.Random(48)
    tx = [rng.getrandbits(32) | 1 for _ in range(3)]
    codec = [rng.getrandbits(32) for _ in range(2)]
    got, samples = await controller(dut, 3_072_000, 2, tx, codec, 6, pad=3)
    assert got[:2] == codec
    frames = decoded(samples, 2, 32)
    sent = [v for f in frames for v in f]
    assert sent[:2] == tx[:2]
    assert [v for v in sent if v] == tx, 'every queued word is sent once'
    assert len(sent) >= 6 and sent[-1] == 0
    check_clock(samples, 3_072_000, 64)


async def target(dut, bclk_hz, frame_words, tx, rx, slip=None, count=None):
    """Run tdm_target on engine 1 and be the controller: send the words `rx`
    on DIN, and leave out one bit clock in frame `slip`. Returns the words
    the host read and the samples (DIN on bit 2, DOUT on bit 3)."""
    spi = await start(dut, 1, program('tdm_target', frame_words), 0x100,
                      out_base=3, in_base=2)
    samples = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            samples.append(spi.ui & 7 | int(dut.uio_out.value) & 8)

    await spi.write(host.engine_addr(1, host.TX_FIFO), tx[:2])
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    task = cocotb.start_soon(record())
    size = 32 * frame_words
    line = [(0, 0)] * 5 + [(1, 0)]
    for k in range(0, len(rx), frame_words):
        bits = [(w >> (31 - i)) & 1 for w in rx[k:k + frame_words] for i in range(32)]
        part = [(int(i == size - 1), b) for i, b in enumerate(bits)]
        if slip == k // frame_words:
            del part[9]
        line += part
    line += [(0, 0)] * 3

    async def clock():
        half, at = CLOCK_HZ / bclk_hz / 2, 0.0
        for fs, bit in line:
            for level in (0, 1):
                spi._pin(0, level)
                if not level:
                    spi._pin(1, fs)
                    spi._pin(2, bit)
                step = int(at + half) - int(at)
                at += half
                await ClockCycles(dut.clk, step)

    clocks = cocotb.start_soon(clock())
    got = await exchange(spi, 1, tx[2:], count or len(rx))
    await clocks
    task.cancel()
    return got, samples


@cocotb.test(skip=oracle is None)
async def chip_tdm_target_8x16(dut):
    """Eight 16-bit slots at 8 kHz in both directions."""
    rng = random.Random(151)
    tx = [rng.getrandbits(32) for _ in range(8)]
    rx = [rng.getrandbits(32) for _ in range(8)]
    got, samples = await target(dut, 1_024_000, 4, tx, rx)
    assert got == rx
    assert decoded(samples, 2, 16)[:2] == [slots(rx[k:k + 4], 16) for k in (0, 4)]
    assert decoded(samples, 3, 16)[:2] == [slots(tx[k:k + 4], 16) for k in (0, 4)]
    # DOUT is stable from 200 ns before the rise to the fall of BCLK.
    up, down = edges(samples, BCLK, True), edges(samples, BCLK, False)
    moves = [k for k in range(1, len(samples)) if (samples[k] ^ samples[k - 1]) & 8]
    for u in up[6:-3]:
        fall = min(d for d in down if d > u)
        assert not [m for m in moves if u - 12 < m <= fall]


@cocotb.test(skip=oracle is None)
async def chip_tdm_target_resync(dut):
    """One 32-bit word a frame at 48 kHz (BCLK 1.536 MHz), as two 16-bit
    slots. A lost bit clock spoils its frame and the next one, then the
    target is back in step."""
    rng = random.Random(152)
    tx = [rng.getrandbits(32) | 1 for _ in range(2)]
    rx = [rng.getrandbits(32) for _ in range(6)]
    # Frame 2 is one clock short, so the target ends it on a bit of frame 3,
    # finds no FS there and waits for the FS at the end of frame 3.
    got, samples = await target(dut, 1_536_000, 1, tx, rx, slip=2, count=5)
    assert got[:2] == rx[:2]
    assert got[2] != rx[2]
    assert got[3:] == rx[4:], [hex(w) for w in got]
    assert decoded(samples, 3, 16)[:2] == [slots([w], 16) for w in tx]


@cocotb.test(skip=oracle is None)
async def chip_tdm_negative(dut):
    """The check can fail: a flipped data bit, and FS one bit clock late."""
    tx = [0x12345678, 0x9ABCDEF0]
    _, samples = await controller(dut, 2_048_000, 2, tx, [0, 0], 2)
    want = slots(tx, 16)
    assert decoded(samples, 2, 16)[0] == want
    down = edges(samples, BCLK, False)
    flipped = list(samples)
    for k in range(down[20], down[21]):
        flipped[k] ^= 4
    got = decoded(flipped, 2, 16)[0]
    assert got[0] == want[0] and got[1] != want[1] and got[2:] == want[2:]
    late = [s & ~FS | (samples[max(0, k - 29)] & FS) for k, s in enumerate(samples)]
    assert decoded(late, 2, 16)[0] != want
