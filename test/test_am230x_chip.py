"""AM230x (DHT22) single-wire sensor bus through the Tiny Tapeout pins (sealed
list #23): the host program against a sensor model, and the sensor program
against a host model. Times are from the AM2302 datasheet.

A reading takes 5.3 ms on the line, so the tests run SPEED times faster: the
clock divider is SPEED times smaller, and the decoder gets a sample rate SPEED
times lower. Every time below is in nominal microseconds."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'am230x'
FOLDER = os.path.join(ROOT, 'programs', 'am230x')
SPEED = 7.5
DIV = round(15 * 256 / SPEED)               # one tick is 1 us / SPEED
STEP = 4                                    # clocks for each sample of the bus
RATE = CLOCK_HZ / STEP / SPEED              # samples per nominal second
US = RATE / 1e6                             # samples per nominal us
LIMITS = {'response low': (75, 85), 'response high': (75, 85), 'bit low': (48, 55),
          '0': (22, 30), '1': (68, 75), 'end': (45, 55)}


class Bus:
    """SDA with a pull-up. `low` is what the model on the other side does."""

    def __init__(self, dut, spi):
        self.dut, self.spi, self.low, self.samples = dut, spi, False, []
        spi._pin(0, 1)

    async def run(self):
        while True:
            await ClockCycles(self.dut.clk, STEP, rising=False)
            out, oe = int(self.dut.uio_out.value) & 1, int(self.dut.uio_oe.value) & 1
            assert not (out and oe), 'drove a 1 on an open-drain line'
            assert not (oe and self.low), 'both sides pull low'
            line = int(not (oe or self.low))
            self.spi._pin(0, line)
            self.samples.append(line)

    async def wait(self, us):
        await ClockCycles(self.dut.clk, max(1, round(us * US * STEP)))

    async def pulse(self, us):
        self.low = True
        await self.wait(us)
        self.low = False


async def start(dut, name, **cfg):
    """Load a program into engine 1 (pin 0 is uio[0], input 0 is ui_in[0])."""
    spi = await reset(dut)
    bus = Bus(dut, spi)
    prog = asm.assemble_file(os.path.join(FOLDER, name + '.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(prog.config(), DIV, in_right=False, **cfg))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    cocotb.start_soon(bus.run())
    await bus.wait(20)
    return spi, bus


def to_bits(reading, flip=0):
    """32-bit reading and the checksum, first bit first."""
    check = (sum(reading.to_bytes(4, 'big')) & 0xFF) ^ flip
    return [(reading << 8 | check) >> (39 - k) & 1 for k in range(40)]


def runs(samples):
    """[(level, first sample, length in nominal us)]"""
    out, at = [], 0
    for k in range(1, len(samples) + 1):
        if k == len(samples) or samples[k] != samples[at]:
            out.append((samples[at], at, (k - at) / US))
            at = k
    return out


def decoded(samples):
    """sigrok: for each frame (its bytes, humidity, temperature, checksum OK)."""
    frames = []
    for _, _, (ann, texts) in oracle.decode(SIGROK_ID, samples, RATE, {'sda': 0},
                                            {'device': 'am230x'}, annotations=True):
        if ann == 1:
            frames.append([[], None, None, None])
        elif ann == 4:
            frames[-1][0].append(int(texts[1], 16))
        elif ann in (5, 6):
            frames[-1][ann - 4] = texts[1].split(' = ')[1]
        elif ann == 7:
            frames[-1][3] = texts[1] == 'OK'
    return frames


def expected(reading):
    """What sigrok has to say about a reading."""
    t = (reading & 0x7FFF) / 10 * (-1 if reading & 0x8000 else 1)
    data = list(reading.to_bytes(4, 'big'))
    return [data + [sum(data) & 0xFF], '%.1f %%' % ((reading >> 16) / 10),
            '%.1f °C' % t, True]


async def sensor(bus, bits, rng, cut=None):
    """Sensor model: waits for a start pulse of 0.8 to 20 ms, then sends `bits`
    with every time drawn from the datasheet range. It stops after `cut` bits."""
    while bus.samples[-1]:
        await bus.wait(1)
    n = 0
    while not bus.samples[-1]:
        await bus.wait(1)
        n += 1
    assert 800 <= n <= 20000, 'start pulse of %d us' % n
    await bus.wait(rng.uniform(20, 190))
    await bus.pulse(rng.uniform(*LIMITS['response low']))
    await bus.wait(rng.uniform(*LIMITS['response high']))
    for b in bits[:cut]:
        await bus.pulse(rng.uniform(*LIMITS['bit low']))
        await bus.wait(rng.uniform(*LIMITS[str(b)]))
    if cut is None:
        await bus.pulse(rng.uniform(*LIMITS['end']))


async def take(spi, count):
    got = []
    for _ in range(400):
        level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2 & 3
        if level:
            got += await spi.read(host.engine_addr(1, host.RX_FIFO), level)
        if len(got) >= count:
            return got
    raise AssertionError('only %d words came' % len(got))


def checked(words):
    """The host's own check of a reading: its value, or None if bad."""
    if 0xFFFFFFFF in words or sum(words[0].to_bytes(4, 'big')) & 0xFF != words[1]:
        return None
    return words[0]


@cocotb.test(skip=oracle is None)
async def chip_am230x_host(dut):
    """Two queued readings from a sensor with random times, the second below
    zero. Checks the start pulse, the pause and both values."""
    rng = random.Random(23)
    spi, bus = await start(dut, 'am230x_host', autopush=True)
    readings = [rng.randrange(1001) << 16 | rng.randrange(800),
                rng.randrange(1001) << 16 | 0x8000 | rng.randrange(1, 400)]
    await spi.write(host.engine_addr(1, host.TX_FIFO), [1000, 5 << 16 | 1000])
    model = cocotb.start_soon(sensor(bus, to_bits(readings[0]), rng))
    got = await take(spi, 2)
    await model
    model = cocotb.start_soon(sensor(bus, to_bits(readings[1]), rng))
    got += await take(spi, 2)
    await model
    await bus.wait(60)
    assert [checked(got[:2]), checked(got[2:])] == readings, [hex(w) for w in got]
    assert decoded(bus.samples) == [expected(r) for r in readings]
    starts = [r for r in runs(bus.samples) if not r[0] and r[2] > 200]
    assert len(starts) == 2
    assert all(abs(us - 1000) < 5 for _, _, us in starts)
    before = [r for r in runs(bus.samples) if r[1] < starts[1][1]][-1]
    assert before[0] and before[2] >= 5 * 64, 'pause before the second reading'


@cocotb.test(skip=oracle is None)
async def chip_am230x_host_errors(dut):
    """No sensor, then a sensor that stops after 5 bits, each reported, then a
    wrong checksum that the host's check and sigrok both find."""
    rng = random.Random(230)
    spi, bus = await start(dut, 'am230x_host', autopush=True)
    await spi.write(host.engine_addr(1, host.TX_FIFO), [850])
    assert await take(spi, 1) == [0xFFFFFFFF]
    reading = 0x028C_015F
    model = cocotb.start_soon(sensor(bus, to_bits(reading), rng, cut=5))
    await spi.write(host.engine_addr(1, host.TX_FIFO), [850])
    assert await take(spi, 1) == [0xFFFFFFFF]
    await model
    assert decoded(bus.samples) in ([], [[[], None, None, None]])
    model = cocotb.start_soon(sensor(bus, to_bits(reading, flip=0x10), rng))
    await spi.write(host.engine_addr(1, host.TX_FIFO), [850])
    got = await take(spi, 2)
    await model
    await bus.wait(60)
    assert got[0] == reading and checked(got) is None
    assert decoded(bus.samples)[-1][3] is False


def check_sensor(samples):
    """Every time of the sensor's answers is inside the datasheet's range."""
    line = runs(samples)
    n = 0
    for k, (level, _, us) in enumerate(line):
        if level or us < 700:
            continue
        n += 1
        answer = [u for _, _, u in line[k + 1:k + 86]]
        assert 20 <= answer[0] <= 200, answer[0]
        names = ['response low', 'response high'] + ['bit low', None] * 40 + ['end']
        for name, u in zip(names, answer[1:]):
            name = name or ('0' if u < 48 else '1')
            low, high = LIMITS[name]
            assert low <= u <= high, (name, u)
    return n


@cocotb.test(skip=oracle is None)
async def chip_am230x_sensor(dut):
    """The chip as the sensor: a pulse that is too short gets no answer, a
    start gets the reading, and the next start gets it again."""
    rng = random.Random(2302)
    spi, bus = await start(dut, 'am230x_sensor', out_right=False)
    reading = rng.randrange(1001) << 16 | 0x8000 | rng.randrange(1, 400)
    await spi.write(host.engine_addr(1, host.TX_FIFO), [reading])
    await bus.pulse(300)
    await bus.wait(250)
    assert bus.samples[-round(200 * US):] == [1] * round(200 * US), 'answered a glitch'
    for low in (800, 1200):
        await bus.pulse(low)
        await bus.wait(30 + 160 + 40 * 100 + 200)
    assert decoded(bus.samples) == [expected(reading)] * 2
    assert check_sensor(bus.samples) == 2


@cocotb.test(skip=oracle is None)
async def chip_am230x_negative(dut):
    """The check can fail: a 0 made as long as a 1 in the recording breaks the
    checksum, and a bit that is too long breaks off the frame."""
    spi, bus = await start(dut, 'am230x_sensor', out_right=False)
    reading = 0x0292_010D
    await spi.write(host.engine_addr(1, host.TX_FIFO), [reading])
    await bus.pulse(1000)
    await bus.wait(30 + 160 + 40 * 90 + 200)
    assert decoded(bus.samples) == [expected(reading)]
    line = runs(bus.samples)
    first = next(k for k, r in enumerate(line) if not r[0] and r[2] > 700) + 5
    at = line[first + 2 * 3][1]             # bit 3 of the humidity, a 0
    assert to_bits(reading)[3] == 0
    longer = bus.samples[:at] + [1] * round(44 * US) + bus.samples[at:]
    frame, = decoded(longer)
    assert frame[3] is False and frame[0][0] == 0x12
    broken = bus.samples[:at] + [1] * round(150 * US) + bus.samples[at:]
    assert not [f for f in decoded(broken) if f[3]]
