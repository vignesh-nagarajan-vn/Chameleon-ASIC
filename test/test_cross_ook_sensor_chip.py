"""On-off keyed weather sensors (programs/ook_sensor) through the chip pins,
187.5 times faster than life: a tick is 1/15 us and stands for 12.5 us, so the
times in the tables are divided by 12.5.

The frames of JUDGED were sent by the chip at the real rate and read by
rtl_433 (test/judges/weather_rtl433.py). They are kept here, so this file
needs no other program. The receivers below are written from the formats that
rtl_433 documents for its decoders 11 and 18, not from the program."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng

UNIT = 12.5                     # us of protocol time in a tick
SCALE = UNIT * 15
PIN = out(0)
TABLES = (0x100, 0x110)

# Model, id, temperature, humidity, frame. Read by rtl_433 23.11.
JUDGED = [
    ('acurite', 129, -14.1, 43, '812f732b4e'),
    ('wh2', 104, 36.0, 17, 'ff468168116a'),
    ('acurite', 251, 2.3, 93, 'fb20175d8f'),
    ('wh2', 65, -27.4, 50, 'ff441912324e'),
]


def symbol(mark, gap):
    return round(mark / UNIT) | round(gap / UNIT) << 16


SETTINGS = {        # 0, 1, start, end, bits, repeats
    'acurite': (symbol(500, 1000), symbol(500, 2000), 0, symbol(500, 8900), 40, 3),
    'wh2': (symbol(1524, 1036), symbol(544, 1036), 0, symbol(0, 30000), 48, 2),
}


def crc8(data):
    c = 0
    for byte in data:
        for k in range(7, -1, -1):
            c = (c << 1 & 255) ^ (0x31 if (c >> 7 ^ byte >> k) & 1 else 0)
    return c


def acurite(pulses):
    """The gap after a mark of 500 us is the bit: 1 ms or 2 ms."""
    rows, row = [], []
    for (_, mark), (_, gap) in zip(pulses[::2], pulses[1::2]):
        assert abs(mark - 500) < 10, 'mark %d' % mark
        if gap > 3000:
            assert abs(gap - 8900) < 20 or len(rows) == 2, 'gap %d' % gap
            rows.append(row)
            row = []
        else:
            assert min(abs(gap - 1000), abs(gap - 2000)) < 10, 'gap %d' % gap
            row.append(int(gap > 1500))
    assert not row and len(rows) == 3 and rows[0] == rows[1] == rows[2], 'three equal frames'
    data = [int(''.join(map(str, rows[0][k:k + 8])), 2) for k in range(0, 40, 8)]
    assert len(rows[0]) == 40 and sum(data[:4]) & 255 == data[4], 'checksum'
    t = (data[1] & 15) << 8 | data[2]
    return data[0], round((t - 4096 if t & 0x800 else t) / 10, 1), data[3]


def wh2(pulses):
    """The mark is the bit: 1.5 ms for a 0, 0.5 ms for a 1. The gap is 1 ms."""
    rows = [[]]
    for (_, mark), (_, gap) in zip(pulses[::2], pulses[1::2]):
        assert min(abs(mark - 544), abs(mark - 1524)) < 10, 'mark %d' % mark
        rows[-1].append(int(mark < 1000))
        if gap > 2000:
            assert len(rows) == 2 or abs(gap - 31036) < 60, 'gap %d' % gap
            rows.append([])
        else:
            assert abs(gap - 1036) < 10, 'gap %d' % gap
    assert len(rows) == 3 and rows[0] == rows[1] and not rows[2], 'two equal frames'
    data = [int(''.join(map(str, rows[0][k:k + 8])), 2) for k in range(0, 48, 8)]
    assert data[0] == 255 and data[1] >> 4 == 4 and crc8(data[1:5]) == data[5], 'checksum'
    t = (data[2] & 7) << 8 | data[3]
    return ((data[1] & 15) << 4 | data[2] >> 4,
            round((-t if data[2] & 8 else t) / 10, 1), data[4])


READ = {'acurite': acurite, 'wh2': wh2}


def frame(model, ident, tenths, humidity):
    if model == 'acurite':
        data = [ident, 0x20 | tenths >> 8 & 15, tenths & 255, humidity]
        return data + [sum(data) & 255]
    t = -tenths | 0x800 if tenths < 0 else tenths
    data = [0x40 | ident >> 4, (ident & 15) << 4 | t >> 8, t & 255, humidity]
    return [255] + data + [crc8(data)]


async def start(dut):
    b = Bench(dut, await reset(dut), scale=SCALE)
    await b.load(0, 'ook_sensor/ook_sensor.cham', UNIT, outs=[PIN], out_right=False)
    await b.start(0)
    return b


async def send(b, at, settings, data):
    """Writes a table, sends it, and returns the pulses with 40 ms after them."""
    data = list(data) + [0] * (-len(data) % 4)
    await b.spi.write(at, list(settings) + [int.from_bytes(bytes(data[k:k + 4]), 'big')
                                            for k in range(0, len(data), 4)])
    begin = b.us()
    await b.put(0, [at])
    await b.until(PIN, 1)
    while b.pin(PIN) or b.us() - b.edges(PIN, begin)[-1][0] < 32000:
        await b.wait(4000)
    return b.pulses(PIN, begin)[1:] + [(0, 40000)]


@cocotb.test()
async def cross_ook_sensor_judged(dut):
    """The four frames that rtl_433 has read, the two makers in turn. Both
    tables are in the memory at the same time."""
    b = await start(dut)
    for k, (model, ident, temperature, humidity, data) in enumerate(JUDGED):
        got = READ[model](await send(b, TABLES[k % 2], SETTINGS[model], bytes.fromhex(data)))
        assert got == (ident, temperature, humidity), (model, got)


@cocotb.test()
async def cross_ook_sensor_random(dut):
    """Random readings of both sensors."""
    b, r = await start(dut), rng('ook sensor')
    for k, model in enumerate(READ):
        ident, tenths, humidity = r.randrange(1, 256), r.randrange(-400, 600), r.randrange(1, 100)
        got = READ[model](await send(b, TABLES[k], SETTINGS[model],
                                     frame(model, ident, tenths, humidity)))
        assert got == (ident, tenths / 10, humidity), (model, got)


@cocotb.test()
async def cross_ook_sensor_tables(dut):
    """Random tables: with and without a start and an end symbol, 1 to 40
    bits. Every mark and every gap is what the table says, to a clock."""
    b, r = await start(dut), rng('ook tables')
    clock = SCALE / 60
    for bits, first, last in ((1, 1, 1), (32, 0, 1), (33, 1, 0), (40, 0, 0)):
        def pair(on=True):
            return (r.randrange(3, 90) if on else 0, r.randrange(58, 200))
        zero, one, head, tail = pair(), pair(), pair() if first else (0, 0), pair(last)
        data = [r.randrange(256) for _ in range(-(-bits // 8))]
        want = []
        for _ in range(2):
            want += [head] if first else []
            want += [(zero, one)[data[k >> 3] >> (7 - k % 8) & 1] for k in range(bits)]
            if last:
                want.append(tail)
            else:
                want[-1] = (want[-1][0], want[-1][1] + tail[1])
        got = await send(b, TABLES[0], [m | g << 16 for m, g in (zero, one, head, tail)]
                         + [bits, 2], data)
        want = [w * UNIT for p in want for w in p]
        assert len(got) == len(want), (bits, len(got), len(want))
        for k, ((_, g), w) in enumerate(zip(got[:-1], want)):
            assert abs(g - w) < 1.1 * clock, (bits, first, last, k, g, w)


@cocotb.test()
async def cross_ook_sensor_negative(dut):
    """The receivers above must notice a wrong checksum, and a table with a
    wrong time."""
    b = await start(dut)
    data = frame('wh2', 65, -274, 50)
    table = list(SETTINGS['wh2'])
    short = [table[0], symbol(700, 1036)] + table[2:]
    for settings, sent, words in ((table, data[:5] + [data[5] ^ 4], 'checksum'),
                                  (short, data, 'mark')):
        try:
            wh2(await send(b, TABLES[0], settings, sent))
        except AssertionError as error:
            assert words in str(error), error
        else:
            raise RuntimeError('a wrong frame passed: ' + words)
