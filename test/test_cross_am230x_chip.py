"""Second reading of AM230x (sealed list #23), written from the README and
the bus timing, without opening the programs or their first test.

Source: general knowledge of the AM2302 datasheet's timing table (release 20
to 200 us, response 75 to 85 us, low 48 to 55 us, 0 high 22 to 30 us, 1 high
68 to 75 us) and search extracts of DHT22 datasheet copies (start pulse of 800
us or more, release 20 to 40 us, response 80 us, 26 to 28 us and 70 us)."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, rng

A, B = bidir(0), bidir(1)
SCALE = 7.5
HOST = dict(in_right=False, autopush=True, push_bits=32)
SENSOR = dict(in_right=False, out_right=False)


def frame(reading):
    data = [reading >> s & 0xFF for s in (24, 16, 8, 0)]
    data.append(sum(data) & 0xFF)
    return [b >> i & 1 for b in data for i in range(7, -1, -1)]


async def sensor_model(b, bits, go, rel, low, high0, high1, stop=40, hold=0):
    """Answers one start pulse. `stop` bits are sent, then the line stays
    low for `hold` us in place of the rest."""
    await b.until(A, 0)
    t = b.us()
    await b.until(A, 1)
    assert b.us() - t >= 800, 'start pulse of %.0f us' % (b.us() - t)
    await b.wait(go)
    b.drive(A, 0)
    await b.wait(rel)
    b.drive(A, None)
    await b.wait(rel)
    for bit in bits[:stop]:
        b.drive(A, 0)
        await b.wait(low)
        b.drive(A, None)
        await b.wait(high1 if bit else high0)
    b.drive(A, 0)
    await b.wait(low if stop == 40 else hold)
    b.drive(A, None)


@cocotb.test()
async def cross_host_limits(dut):
    """Every time at its lower, then at its upper end, with readings of all
    0s and with a sign bit."""
    b = Bench(dut, await reset(dut), scale=SCALE, od=[A])
    await b.load(0, 'am230x/am230x_host.cham', 1.0, outs=[A], ins=[A], **HOST)
    await b.start(0)
    r = rng('am1')
    for reading, times in ((0x0000_0000, (20, 75, 48, 22, 68)),
                           (0x03E7_8001, (200, 85, 55, 30, 75)),
                           (r.getrandbits(32), (30, 85, 48, 30, 68)),
                           (r.getrandbits(32), (40, 75, 55, 22, 75))):
        model = cocotb.start_soon(sensor_model(b, frame(reading), *times))
        got = cocotb.start_soon(b.get(0, 2, 20_000))
        await b.put(0, [2 << 16 | 800])
        data, check = await got
        assert data == reading, (hex(data), hex(reading), times)
        assert check & 0xFF == sum(reading.to_bytes(4, 'big')) & 0xFF
        await model


@cocotb.test()
async def cross_host_dead_sensor(dut):
    """A sensor that dies in the last bit with the line low, and a good
    reading after it."""
    b = Bench(dut, await reset(dut), scale=SCALE, od=[A])
    await b.load(0, 'am230x/am230x_host.cham', 1.0, outs=[A], ins=[A], **HOST)
    await b.start(0)
    r = rng('am4')
    model = cocotb.start_soon(sensor_model(b, frame(0x1234_5678), 30, 80, 50, 26, 70,
                                           stop=39, hold=400))
    got = cocotb.start_soon(b.get(0, 2, 20_000))
    await b.put(0, [2 << 16 | 1000])
    data, check = await got
    assert data == 0x1234_5678 and check == 0xFFFF_FFFF, (hex(data), hex(check))
    await model
    reading = r.getrandbits(32)
    cocotb.start_soon(sensor_model(b, frame(reading), 30, 80, 50, 26, 70))
    got = cocotb.start_soon(b.get(0, 2, 20_000))
    await b.put(0, [20 << 16 | 1000])
    assert (await got)[0] == reading


@cocotb.test()
async def cross_sensor_update(dut):
    """A new reading arrives while the last one is on the line: the frame on
    the line stays whole and the next start gets the new one. The checksum
    carries over 0xFF. All times are inside the table."""
    b = Bench(dut, await reset(dut), scale=SCALE, od=[A])
    await b.load(0, 'am230x/am230x_sensor.cham', 1.0, outs=[A], ins=[A], **SENSOR)
    await b.start(0)
    r = rng('am2')
    old, new = 0xFFFF_FFFF, r.getrandbits(32)
    await b.put(0, [old])
    await b.wait(100)
    for want, start in ((old, 800), (new, 3000)):
        b.drive(A, 0)
        await b.wait(start)
        b.drive(A, None)
        t = b.us()
        if want == old:
            await b.wait(2000)
            await b.put(0, [new])
        while b.us() - t < 6500:
            await b.wait(100)
        p = b.pulses(A, t + 0.01)
        assert p[0][0] == 1 and 20 <= p[0][1] <= 200, p[0]
        assert all(74 <= w <= 86 for _, w in p[1:3]), p[1:3]
        lows, highs = p[3::2], p[4::2]
        assert len(highs) == 40 and len(lows) == 41, len(p)
        assert all(lv == 0 and 47 <= w <= 56 for lv, w in lows), lows
        assert all(21 <= w <= 31 or 67 <= w <= 76 for _, w in highs), highs
        assert [int(w > 50) for _, w in highs] == frame(want)
        await b.wait(1000)


@cocotb.test()
async def cross_host_and_sensor(dut):
    """Both programs on one wire: three readings queued without a rest."""
    b = Bench(dut, await reset(dut), scale=SCALE, od=[A, B], ties=[[A, B]])
    await b.load(0, 'am230x/am230x_host.cham', 1.0, outs=[A], ins=[A], **HOST)
    await b.load(1, 'am230x/am230x_sensor.cham', 1.0, base=0x200, outs=[B], ins=[B],
                 **SENSOR)
    r = rng('am3')
    words = [r.getrandbits(32) for _ in range(2)]
    await b.start(1, 0)
    got = cocotb.start_soon(b.get(0, 6, 40_000))
    await b.put(1, words[:1])
    await b.wait(100)
    await b.put(0, [2 << 16 | 800] * 2)
    await b.wait(8000)
    await b.put(1, words[1:])
    await b.put(0, [100 << 16 | 1000])
    got = await got
    assert got[0::2] == [words[0], words[0], words[1]], [hex(w) for w in got]
    assert all(c & 0xFF == sum(w.to_bytes(4, 'big')) & 0xFF
               for w, c in zip(got[0::2], got[1::2]))
