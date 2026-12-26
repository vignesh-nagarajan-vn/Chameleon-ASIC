"""AX.25 packet radio (programs/ax25) through the chip pins. The line runs 1000
times faster than 1200 bit/s, the tones at their real rate.

The frame of cross_ax25_judged was sent by the chip at the real rate and read
by multimon-ng (test/judges/ax25_multimon.py). Its bits are kept here, so this
file needs no other program. The receiver below is written from the frame format
(AX.25 2.2 section 3, CRC-16/X.25) and not from the program."""

import math
import os

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT
from blind_bench import CLOCK_PS, Bench, bidir, out, rng, ui
from chameleon import asm, host

SCALE = 1000
BIT = 50 * CLOCK_PS / 1e6 * SCALE       # us of protocol time, 50 clocks
LINE, KEY, TONE = bidir(0), out(1), out(0)
FLAG = [0, 1, 1, 1, 1, 1, 1, 0]

# N0CALL-7 to APRS, text ">Chameleon~~", 16 flags before and 2 after. A command
# of version 2 (AX.25 2.2, 6.1.2). Read as such by multimon-ng 1.3.0.
JUDGED = (bytes.fromhex('82a0a4a64040e' '09c608682989' '86f03f0') + b'>Chameleon~~')
JUDGED_BITS = (
    '00000001000000010000000100000001000000010000000100000001000000010000000100000001'
    '00000001000000010000000100000001000000010000000100101011010100110110110011101100'
    '10101001010101101010111101111011010100010001010011010100101110110100010000001000'
    '11101010101011111000000101110101101011000110101110011100011001000101110001100100'
    '01111100010000111011111100100000011000111001101010010000000100000001')


def fcs(data):
    """CRC-16/X.25, low byte first."""
    c = 0xFFFF
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = c >> 1 ^ (0x8408 if c & 1 else 0)
    return (c ^ 0xFFFF).to_bytes(2, 'little')


def words(data, flags=16):
    return [len(data) | flags - 1 << 16] + [
        int.from_bytes(data[k:k + 4], 'little') for k in range(0, len(data), 4)]


async def lane(spi, poly=0x1021):
    """The settings of lane 0."""
    await spi.write(host.lane_addr(0, host.L_DIV), [50 * 256])
    await spi.write(host.lane_addr(0, host.L_CTRL), [host.lane_ctrl(16, stuff_n=5)])
    for offset, word in host.lane_crc_preset('a', 16, poly, 0xFFFF, 0xFFFF):
        await spi.write(host.lane_addr(0, offset), [word])


async def setup(dut, poly=0x1021):
    b = Bench(dut, await reset(dut), scale=SCALE)
    await lane(b.spi, poly)
    await b.load(0, 'ax25/ax25_tx.cham', SCALE / 15, outs=[KEY])
    await b.spi.write(host.xbar_bidir_addr(0), [host.route(host.src_lane(0),
                                                           host.src_engine(0, 0))])
    await b.start(0)
    return b


async def send(b, sent):
    """Queue the host words and wait until the transmitter is off. Returns the
    levels of the line, one for each bit."""
    start = b.us()
    await b.put(0, sent)
    if not b.pin(KEY):
        assert await b.until(KEY, 1, timeout=100 * BIT) is not None
    assert await b.until(KEY, 0, timeout=4000 * BIT) is not None, 'the transmitter stays on'
    end = b.us()
    edges = [(t, v) for t, v in b.edges(LINE, start) if t > start]
    levels = []
    for (t, v), (u, _) in zip(edges, edges[1:] + [(end, 0)]):
        count = (u - t) / BIT
        assert abs(count - round(count)) < 0.05 or u == end, 'an edge %.2f bits off' % count
        levels += [v] * round(count)
    return levels


def receive(levels, before=1):
    """NRZI, flags, stuffing, check sequence. Returns the good frames, the bad
    ones and the number of flags."""
    bits = [int(a == b) for a, b in zip([before] + levels, levels)]
    good, bad, flags, k, frame = [], [], 0, 0, []
    while k < len(bits):
        if bits[k:k + 8] == FLAG:
            flags += 1
            k += 8
            if frame:
                data = bytes(sum(b << n for n, b in enumerate(frame[i:i + 8]))
                             for i in range(0, len(frame) - 7, 8))
                ok = len(frame) % 8 == 0 and len(data) > 2 and fcs(data[:-2]) == data[-2:]
                (good if ok else bad).append(data[:-2])
            frame, ones = [], 0
            continue
        if not flags:
            k += 1
            continue
        if ones == 5:
            ones = 0
            if bits[k]:                         # a sixth 1 that is no flag
                return good, bad + ['six ones'], flags
        else:
            frame.append(bits[k])
            ones = ones + 1 if bits[k] else 0
        k += 1
    return good, bad, flags


@cocotb.test()
async def cross_ax25_idle(dut):
    """Started without a host word: the transmitter is off and the line is 1.
    This test loads the chip without Bench, so that scripts/lane_matrix.py can
    read the lane's settings from it."""
    spi = await reset(dut)
    await lane(spi)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs/ax25/ax25_tx.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0), host.cfg_words(prog.config(), 0x100))
    await spi.write(host.xbar_out_addr(1), [host.route(host.src_engine(0, 0))])
    await spi.write(host.xbar_bidir_addr(0), [host.route(host.src_lane(0),
                                                         host.src_engine(0, 0))])
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 500)
    assert (int(dut.uo_out.value) >> 1 & 1, int(dut.uio_out.value) & 1) == (0, 1)


@cocotb.test()
async def cross_ax25_judged(dut):
    """The frame that multimon-ng has read, bit by bit."""
    b = await setup(dut)
    levels = await send(b, words(JUDGED))
    assert receive(levels) == ([JUDGED], [], 18)
    got = ''.join(map(str, levels))
    assert got[:len(JUDGED_BITS)] == JUDGED_BITS, got


def ends_in_ones(r):
    """A frame whose check sequence ends with five ones, so that a stuffed bit
    stands between it and the flag."""
    while True:
        data = bytes(r.randrange(256) for _ in range(17))
        if fcs(data)[1] >> 3 == 31:
            return data


@cocotb.test()
async def cross_ax25_random(dut):
    """Frames of every length modulo 4 queued together, one of them all ones,
    and one with a stuffed bit after its check sequence. They follow each other
    in one transmission. Then a new transmission starts from the idle line."""
    b, r = await setup(dut), rng('ax25')
    frames = [bytes(r.randrange(256) for _ in range(n)) for n in (16, 21, 18, 19)]
    frames[1:1] = [b'\xff' * 17, ends_in_ones(r)]
    counts = [r.randrange(1, 5) for _ in frames]
    got, bad, flags = receive(await send(
        b, [w for f, n in zip(frames, counts) for w in words(f, n)]))
    assert (got, bad) == (frames, []), (got, bad)
    assert flags == sum(counts) + 2 * len(frames)
    await b.wait(20 * BIT)
    assert b.pin(LINE), 'the idle line is 1'
    got, bad, _ = receive(await send(b, words(frames[0], 2)))
    assert (got, bad) == (frames[:1], [])


@cocotb.test()
async def cross_ax25_negative(dut):
    """The receiver above must notice one wrong level on the line, and a lane
    with a wrong polynomial."""
    b = await setup(dut, poly=0x1001)
    good, bad, _ = receive(await send(b, words(JUDGED)))
    assert good == [] and len(bad) == 1
    levels = [int(c) for c in JUDGED_BITS]
    assert receive(levels)[0] == [JUDGED]
    levels[200] ^= 1
    assert receive(levels)[0] == []


@cocotb.test()
async def cross_ax25_tone(dut):
    """The tone at its real rate: 2200 Hz for a 0 and 1200 Hz for a 1 within
    1 %, a sine and not a square wave, and no jump where the bit changes."""
    b = Bench(dut, await reset(dut))
    b.drive(ui(0), 0)
    await b.load(1, 'ax25/afsk_tone.cham', 1 / 15, outs=[None, TONE], ins=[ui(0)])
    await b.start(1)
    await b.wait(20)
    start = b.us()
    await b.wait(1000)
    b.drive(ui(0), 1)
    change = b.us()
    await b.wait(1700)
    end = b.us()
    # The mean over 26 us, every 5.2 us: 30 and 6 turns of the program's loop.
    pulses, edges = [], b.edges(TONE, start) + [(end, 0)]
    for (t, v), (u, _) in zip(edges, edges[1:]):
        if v:
            pulses.append((t, u))
    wave = []
    for n in range(int((end - start) / 5.2) - 5):
        t = start + 5.2 * n
        wave.append((t + 13, sum(max(0, min(u, t + 26) - max(s, t)) for s, u in pulses) / 26 - .5))

    def fit(first, last, hertz):
        """(amplitude, rest) of the best sine of a frequency."""
        part = [(t, v) for t, v in wave if first < t < last]
        w = 2 * math.pi * hertz / 1e6
        s = 2 * sum(v * math.sin(w * t) for t, v in part) / len(part)
        c = 2 * sum(v * math.cos(w * t) for t, v in part) / len(part)
        rest = sum((v - s * math.sin(w * t) - c * math.cos(w * t)) ** 2 for t, v in part)
        return math.hypot(s, c), math.sqrt(rest / len(part)), math.atan2(c, s) + w * change
    # Whole turns: 2 of 2200 Hz are 909 us, 2 of 1200 Hz are 1667 us.
    low = fit(change - 13 - 909, change - 13, 2200)
    high = fit(change + 13, change + 13 + 1667, 1200)
    for name, (size, rest, _) in (('2200 Hz', low), ('1200 Hz', high)):
        dut._log.info('%s: amplitude %.3f, rest %.3f', name, size, rest)
        assert size > 0.38 and rest < 0.03, name
    jump = (high[2] - low[2] + math.pi) % (2 * math.pi) - math.pi
    dut._log.info('phase step where the bit changes: %.3f of a turn', jump / 2 / math.pi)
    assert abs(jump) < 0.3
