"""Cross test of programs/modbus by a session that did not write it and did
not open the programs or their test (docs/prereg/cross-test-brief.md).

Source of the rules: "Specification and Implementation Guide for MODBUS over
serial line" (modbus.org), section RTU transmission mode, opened for this
test: 8E1, CRC low byte first, at most 256 bytes, 3.5 characters of silence
between frames, no more than 1.5 inside one."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

BIT = 16 / 15                 # us at 937.5 kbit/s
CHAR = 11 * BIT
RX, LINE, DE = ui(0), out(0), out(1)
BUF = 0x200


def crc(data):
    c = 0xFFFF
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = c >> 1 ^ (0xA001 if c & 1 else 0)
    return [c & 0xFF, c >> 8]


def pack(data):
    return [int.from_bytes(bytes(data[k:k + 4]), 'little') for k in range(0, len(data), 4)]


async def setup(dut, tx=False, rx=False):
    b = Bench(dut, await reset(dut))
    b.drive(RX, 1)
    await b.spi.write(BUF, [0] * 0x150)     # simulation memory starts as X
    base = 0
    if tx:
        base = len((await b.load(0, 'modbus/modbus_tx.cham', BIT / 16, outs=[LINE, DE])).words)
    if rx:
        await b.load(1, 'modbus/modbus_rx.cham', BIT / 16, base=base, ins=[RX])
    await b.start(*([0] if tx else []), *([1] if rx else []))
    await b.wait(5 * CHAR)
    return b


async def byte(b, value, speed=1.0, bits=11):
    frame = [0] + [value >> k & 1 for k in range(8)]
    frame += [sum(frame) % 2, 1]
    for v in frame[:bits]:
        b.drive(RX, v)
        await b.wait(BIT * speed)
    b.drive(RX, 1)


async def frame(b, data, silence=3.5, speed=1.0):
    for v in data:
        await byte(b, v, speed)
    await b.wait(silence * CHAR)


async def result(b, buffer):
    (word,) = await b.get(1, 1)
    n = word & 0xFFFF
    words = await b._host(b.spi.read, buffer, (n + 3) // 4) if n and n <= 256 else []
    return word >> 16, list(b''.join(w.to_bytes(4, 'little') for w in words)[:n])


def line_bytes(b):
    """An independent 8E1 reader of the chip's line: [(start us, byte)]."""
    edges = b.edges(LINE)
    def at(t):
        return [lv for x, lv in edges if x <= t][-1]
    result_, t = [], 0
    for x, lv in edges[1:]:
        if lv or x < t:
            continue
        bits = [at(x + (k + 0.5) * BIT) for k in range(11)]
        assert bits[0] == 0 and bits[10] == 1 and sum(bits[1:10]) % 2 == 0, bits
        result_.append((x, sum(v << k for k, v in enumerate(bits[1:9]))))
        t = x + 10.4 * BIT
    return result_


@cocotb.test()
async def cross_modbus_tx_lengths(dut):
    """Queued messages of 2 to 7 bytes: bytes, CRC, no gap over 1.5 characters
    in a frame, 3.5 characters between frames, driver enable around each."""
    b = await setup(dut, tx=True)
    r = rng('modbus tx')
    sent, words = [], []
    for n in (2, 3, 4, 5, 6, 7):
        data = [r.randrange(256) for _ in range(n)]
        await b._host(b.spi.write, BUF + 8 * n, pack(data))
        sent.append(data + crc(data))
        words.append(BUF + 8 * n | n << 16)
    await b.put(0, words)
    await b.wait(50 * CHAR)
    got, frames = line_bytes(b), []
    for k, (t, v) in enumerate(got):
        if k and t - got[k - 1][0] - CHAR <= 1.5 * CHAR:
            frames[-1].append((t, v))
        else:
            assert not k or t - got[k - 1][0] - CHAR >= 3.5 * CHAR - 0.1, 'silence too short'
            frames.append([(t, v)])
    assert [[v for _, v in f] for f in frames] == sent
    enable = b.edges(DE)
    for f in frames:
        for t in (f[0][0] + 0.01, f[-1][0] + CHAR - 0.05):
            assert [lv for x, lv in enable if x <= t][-1] == 1, 'driver off inside a frame'


@cocotb.test()
async def cross_modbus_rx_after_errors(dut):
    """The frame after a broken one arrives when it keeps 3.5 characters: after
    a short frame, one cut inside a character, one or one with a 2 character
    pause."""
    b = await setup(dut, rx=True)
    r = rng('modbus rx')
    for kind in ('short', 'cut', 'pause'):
        good = [r.randrange(256) for _ in range(r.randrange(2, 8))]
        good += crc(good)
        await b.put(1, [BUF, BUF + 64])
        await b.wait(2 * CHAR)
        broken = [r.randrange(256) for _ in range(4)]
        broken += crc(broken)
        if kind == 'short':
            await frame(b, broken[:3])
        elif kind == 'cut':
            for v in broken[:4]:
                await byte(b, v)
            await byte(b, 0x00, bits=5)
            await b.wait(3.5 * CHAR + 6 * BIT)
        else:
            await frame(b, broken[:3], silence=2)
            await frame(b, broken[3:])
        await frame(b, good, silence=5)
        status, data = await result(b, BUF)
        assert status, (kind, 'the broken frame is reported as good')
        status, data = await result(b, BUF + 64)
        assert (status, data) == (0, good), (kind, status, data, good)


@cocotb.test()
async def cross_modbus_rx_start_glitch(dut):
    """FV-16: a low pulse of a quarter bit on the idle line was taken for the
    character 0xFF, and a good frame 3.5 characters later was lost. The Modbus
    guide has no rule for this. Usual UART practice checks the middle of the
    start bit."""
    b = await setup(dut, rx=True)
    good = [0x11, 0x06, 0, 1, 0, 3]
    good += crc(good)
    await b.put(1, [BUF])
    await b.wait(2 * CHAR)
    b.drive(RX, 0)
    await b.wait(BIT / 4)
    b.drive(RX, 1)
    await b.wait(3.5 * CHAR)
    await frame(b, good, silence=5)
    assert await result(b, BUF) == (0, good)


@cocotb.test()
async def cross_modbus_rx_late_buffer(dut):
    """A buffer posted in the middle of a frame gets the next whole frame, not
    the rest of this one."""
    b = await setup(dut, rx=True)
    first = [0x11, 0x03, 0, 0x6B, 0, 3]
    first += crc(first)
    second = [0x11, 0x06, 0, 1, 0, 3]
    second += crc(second)
    task = cocotb.start_soon(frame(b, first))
    await b.wait(2.5 * CHAR)
    await b.put(1, [BUF])
    await task
    await frame(b, second, silence=5)
    assert await result(b, BUF) == (0, second)


@cocotb.test()
async def cross_modbus_largest(dut):
    """The largest frame, 256 bytes with the CRC, from the sender to the
    receiver, and a short frame queued behind it."""
    b = await setup(dut, tx=True, rx=True)
    r = rng('modbus largest')

    async def wire():
        while True:
            b.drive(RX, b.pin(LINE))
            await b.changed.wait()

    cocotb.start_soon(wire())
    data = [r.randrange(256) for _ in range(254)]
    await b._host(b.spi.write, BUF, pack(data))
    await b.put(1, [BUF + 0x80, BUF + 0x100])
    await b.wait(CHAR)
    await b.put(0, [BUF | 254 << 16, BUF | 6 << 16])
    await b.wait(275 * CHAR)
    assert await result(b, BUF + 0x80) == (0, data + crc(data))
    assert await result(b, BUF + 0x100) == (0, data[:6] + crc(data[:6]))


# Added with the fix, by a session that had read the program.
@cocotb.test()
async def cross_modbus_rx_glitch_after_frame(dut):
    """FV-16 behind a frame: a pulse of a quarter bit 0.3, 1 and 2.5 characters
    after it. The frame is good, and so is the next one, 5 characters later."""
    b = await setup(dut, rx=True)
    r = rng('modbus glitch')
    for after in (0.3, 1, 2.5):
        frames = []
        await b.put(1, [BUF, BUF + 64])
        for wait in (after, None):
            data = [r.randrange(256) for _ in range(4)]
            data += crc(data)
            frames.append(data)
            await frame(b, data, silence=0)
            if wait:
                await b.wait(wait * CHAR)
                b.drive(RX, 0)
                await b.wait(BIT / 4)
                b.drive(RX, 1)
                await b.wait((5 - wait) * CHAR - BIT / 4)
        await b.wait(5 * CHAR)
        for data, buffer in zip(frames, (BUF, BUF + 64)):
            assert await result(b, buffer) == (0, data), (after, buffer)
