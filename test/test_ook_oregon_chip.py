"""Oregon Scientific weather sensors through the chip pins (public draw #27):
version 2.1 and 3 frames on ook_tx and ook_rx."""

import cocotb

from test import reset
from draw_bench import DrawBench, rng, stack, named, refused
from draw_ook import OokLink, ook_sender, KEY, SLICER

SIGROK_ID = 'ook_oregon'
RATE = 8e6
BIT = 976.5625 / 120                           # us; the sensors send at 1024 bit/s


def nibbles(values):
    return [v >> k & 1 for v in values for k in range(4)]


class Reading:
    """A temperature and humidity message: sensor id, channel, rolling code,
    flags, temperature in tenths (BCD, lowest digit first), sign, humidity."""

    def __init__(self, r, version):
        self.version = version
        self.sensor = 0xF824 if version == 3 else 0x1A2D
        self.channel = r.randrange(1, 4)
        self.rolling = r.randrange(256)
        self.low = r.randrange(2)
        self.tenths = r.randrange(-300, 500)
        self.humidity = r.randrange(20, 99)

    def bits(self):
        t = abs(self.tenths)
        body = [self.sensor >> s & 15 for s in (12, 8, 4, 0)]
        body.append(self.channel if self.version == 3 else 1 << self.channel - 1)
        body += [self.rolling & 15, self.rolling >> 4, 4 * self.low, t % 10, t // 10 % 10,
                 t // 100, 8 * (self.tenths < 0), self.humidity % 10, self.humidity // 10]
        if self.version == 3:
            body.append(0)                     # the comfort digit
        total = sum(body) - (10 if self.version == 2 else 0)
        body += [total & 15, total >> 4 & 15]
        if self.version == 3:
            return [1] * 24 + nibbles([0xA]) + nibbles(body) + [0] * 4
        # Version 2.1 sends each bit twice, first inverted.
        plain = [1] * 16 + nibbles([0xA]) + nibbles(body)
        return [v for p in plain for v in (1 - p, p)]

    def lines(self):
        yield ('Ch %d' % self.channel)
        yield 'Batt Low' if self.low else 'Batt OK'
        yield '%s%g\u2103' % ('-' if self.tenths < 0 else '+', abs(self.tenths) / 10)
        yield 'Hum %d%%' % self.humidity


def check(samples, reading):
    got = named(SIGROK_ID, stack([('ook', {}), (SIGROK_ID, {})], samples, RATE, {'data': 0}))
    text = [t for _, t in got]
    want = list(reading.lines())
    assert [t for t in text if t in want] == want and \
        any(t.startswith('Checksum OK') for t in text), (text, want)


def readings(r):
    return [Reading(r, 3), Reading(r, 2)]


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_oregon_sensor_and_negative(dut):
    b = DrawBench(dut, await reset(dut))
    link = await OokLink(b, BIT).open()
    for reading in readings(rng('sensor')):
        begin, data = b.us(), reading.bits()
        await link.send(data)
        await b.wait(len(data) * BIT + 6 * BIT)
        samples = b.samples((KEY,), RATE, start=begin)
        check(samples, reading)
        at = b.edges(KEY, begin)[0][0] + (len(data) - 29) * BIT
        dut._log.info(refused(check, b.samples((KEY,), RATE, start=begin,
                                               flip=[(KEY, at, at + BIT)]), reading))
        reading.humidity ^= 1
        dut._log.info(refused(check, samples, reading))


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_oregon_station(dut):
    b = DrawBench(dut, await reset(dut))
    link = await OokLink(b, BIT).open()
    for reading in readings(rng('station')):
        begin, data = b.us(), reading.bits()
        reader = cocotb.start_soon(link.receive(data))
        await b.wait(4 * BIT)
        await ook_sender(b, SLICER, data, BIT)
        assert await reader == data
        await b.wait(6 * BIT)
        check(b.samples((SLICER,), RATE, start=begin), reading)
