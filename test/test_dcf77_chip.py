"""DCF77 time code through the chip pins: the time source and the receiver
(sealed list #25).

A minute takes a minute, so the tests run everything SCALE times faster: the
engine dividers are SCALE times smaller (1.0 instead of 60000) and the sample
rate given to sigrok is SCALE times lower. Times below are in milliseconds
of the real signal."""

import calendar
import datetime
import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle
from chameleon import asm, host

SIGROK_ID = 'dcf77'
SCALE = 60_000
DIV = 0xEA6000 // SCALE
STEP = 4                                    # clocks per sample
RATE = 60e6 / STEP / SCALE                  # 250 samples per second at 60 MHz
MS = RATE / 1000


def bcd(value, n):
    code = value // 10 << 4 | value % 10
    return [code >> k & 1 for k in range(n)]


def minute_bits(t, summer=False, special=0, leap=False, leap_now=False):
    """Seconds 0 to 58 (or 59) of the minute that announces time t, in the
    order of the time code."""
    bits = [0] + [special >> k & 1 for k in range(14)]
    bits += [0, 0, int(summer), int(not summer), int(leap), 1]
    for group in (bcd(t.minute, 7), bcd(t.hour, 6),
                  bcd(t.day, 6) + bcd(t.isoweekday(), 3) + bcd(t.month, 5)
                  + bcd(t.year % 100, 8)):
        bits += group + [sum(group) % 2]
    return bits + [0] * int(leap_now)


def source_words(bits):
    """Host words of dcf77_source for one minute."""
    value = sum(b << k for k, b in enumerate(bits))
    return [int(len(bits) == 60) | (value & 0x7FFFFFFF) << 1, value >> 31]


def expected(t):
    """The fields sigrok must show for time t."""
    return {'Minutes': str(t.minute), 'Hours': str(t.hour), 'Day': str(t.day),
            'Day of week': '%d (%s)' % (t.isoweekday(), calendar.day_name[t.weekday()]),
            'Month': '%d (%s)' % (t.month, calendar.month_name[t.month]),
            'Year': str(t.year % 100),
            'Minute parity': 'OK', 'Hour parity': 'OK', 'Date parity': 'OK'}


def sigrok(samples):
    """(one dict of fields per minute, warnings)."""
    minutes, warnings = [], []
    for _, _, (ann, texts) in oracle.decode(SIGROK_ID, samples, RATE, {'data': 0},
                                            annotations=True):
        if ann == 0:
            minutes.append({})
        elif ann in (17, 18):
            continue
        elif ann == 19:
            warnings.append(texts[0])
        elif ':' in texts[0]:
            name, value = texts[0].split(': ')
            minutes[-1][name] = value
    return minutes, warnings


def receiver_minute(first, second):
    """Decode the receiver's two words: None for a bad minute, else (time
    fields, parities right, the 59 bits)."""
    if first >> 27 not in (27, 28):
        return None
    bits = [second >> k & 1 for k in range(32)] + [first >> k & 1 for k in range(27)]

    def num(a, n):
        v = sum(b << k for k, b in enumerate(bits[a:a + n]))
        return (v >> 4) * 10 + (v & 15)
    ok = all(sum(bits[a:b]) % 2 == 0 for a, b in ((21, 29), (29, 36), (36, 59)))
    return (num(50, 8), num(45, 5), num(36, 6), num(29, 6), num(21, 7)), ok, bits


def fields(t):
    return (t.year % 100, t.month, t.day, t.hour, t.minute)


def moment(rng):
    return datetime.datetime(2000, 1, 1) + datetime.timedelta(minutes=rng.randrange(99 * 525600))


async def start(dut, source):
    """Receiver on engine 1 and ui_in[0]; the source on engine 0, uo_out[0]."""
    spi = await reset(dut)
    base = 0
    for engine, name, cfg in ((1, 'dcf77_receiver', {}), (0, 'dcf77_source', {'autopull': True})):
        if engine == 0 and not source:
            continue
        path = os.path.join(ROOT, 'programs', 'dcf77', name + '.cham')
        prog = asm.assemble_file(path, base)[0]
        await spi.write(prog.base, prog.words)
        base += len(prog.words)
        await spi.write(host.engine_addr(engine, host.CFG0),
                        host.cfg_words(prog.config(), DIV, **cfg))
        await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])
    return spi


async def receiver_words(spi):
    status = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
    if status >> 2 & 3 < 2:
        return None
    return await spi.read(host.engine_addr(1, host.RX_FIFO), 2)


@cocotb.test(skip=oracle is None)
async def chip_dcf77_source_and_receiver(dut):
    """Three minutes in a row, the second with a leap second, from the source
    to the pad and back into the receiver. Sigrok and the pulse times judge
    the source; the receiver must give back all three times."""
    spi = await start(dut, source=True)
    rng = random.Random(77)
    times = [moment(rng) for _ in range(3)]
    minutes = [minute_bits(times[0], special=0x1555),
               minute_bits(times[1], summer=True, leap=True, leap_now=True),
               minute_bits(times[2], special=0x2ACE)]
    samples = []

    async def record():
        while True:
            await ClockCycles(dut.clk, STEP, rising=False)
            out = int(dut.uo_out.value)
            spi._pin(0, out & 1)
            samples.append(out & 1)

    recorder = cocotb.start_soon(record())
    got = []

    async def wait_room():
        """Until the source has taken both words of a minute (second 31)."""
        while (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3:
            await ClockCycles(dut.clk, 500)
            word = await receiver_words(spi)
            got.extend([word] if word else [])

    for bits in minutes:
        await wait_room()
        await spi.write(host.engine_addr(0, host.TX_FIFO), source_words(bits))
    await wait_room()
    await ClockCycles(dut.clk, round(30.5 * RATE * STEP))     # 1.5 s after the last pulse
    got.append(await receiver_words(spi))
    recorder.cancel()

    # Pulses: 100 or 200 ms at each second, none in the last second.
    level = [0] + samples
    rises = [k for k in range(1, len(level)) if level[k] and not level[k - 1]]
    falls = [k for k in range(1, len(level)) if not level[k] and level[k - 1]]
    second = 0
    want = []
    for bits in minutes:
        want += [(second + n, 200 if b else 100) for n, b in enumerate(bits)]
        second += len(bits) + 1
    assert len(rises) == len(falls) == len(want), (len(rises), len(want))
    for (n, width), r, f in zip(want, rises, falls):
        assert abs((r - rises[0]) / RATE - n) < 0.005, (n, (r - rises[0]) / RATE)
        assert abs((f - r) / MS - width) <= 4, (n, width, (f - r) / MS)

    seen, warnings = sigrok(samples)
    assert len(seen) == 2
    for t, fields_seen in zip(times[1:], seen):
        for name, value in expected(t).items():
            assert fields_seen[name] == value, (t, name, fields_seen)
    assert [m['CEST'] for m in seen] == ['in effect', 'not in effect']
    assert [m['Leap second announcement'] for m in seen] == ['active', 'not active']
    assert [m['Special bits'] for m in seen] == ['{:014b}'.format(v) for v in (0, 0x2ACE)]
    # The decoder knows no leap seconds: second 59 is one bit too many.
    assert warnings == ['Invalid DCF77 bit: 59']

    # The receiver was on for more than 1.35 s before the first pulse and took
    # that for a mark, so it has all three minutes.
    assert [w[0] >> 27 for w in got] == [27, 28, 27]
    assert [receiver_minute(*w) for w in got] == \
        [(fields(t), True, bits[:59]) for t, bits in zip(times, minutes)]


class Line:
    """The pulse output of a radio clock module on ui_in[0]."""

    def __init__(self, dut, spi):
        self.dut, self.spi, self.samples = dut, spi, []

    async def hold(self, level, ms):
        self.spi._pin(0, level)
        for _ in range(round(ms * MS)):
            self.samples.append(level)
            await ClockCycles(self.dut.clk, STEP)

    async def second(self, bit, jitter=0, spike=False):
        width = (200 if bit else 100) + jitter
        await self.hold(1, width)
        if spike:
            await self.hold(0, 400 - width)
            await self.hold(1, 20)
            await self.hold(0, 580)
        else:
            await self.hold(0, 1000 - width)


@cocotb.test(skip=oracle is None)
async def chip_dcf77_negative(dut):
    """A radio signal with pulses up to 36 ms off and noise spikes: one minute
    with a wrong bit, which the parity shows, one with a lost pulse, which
    the receiver marks as bad."""
    spi = await start(dut, source=False)
    line = Line(dut, spi)
    rng = random.Random(58)
    times = [moment(rng) for _ in range(2)]
    await line.hold(0, 300)
    for bit in (1, 0):                       # seconds 57 and 58
        await line.second(bit)
    await line.hold(0, 1000)
    wrong = minute_bits(times[0])
    wrong[23] ^= 1                           # a minute bit: P1 no longer fits
    for n, b in enumerate(wrong):
        await line.second(b, rng.choice((-36, 0, 36)), spike=n in (30, 40))
    await line.hold(0, 1000)
    first = await receiver_words(spi)
    assert first is not None
    when, ok, bits = receiver_minute(*first)
    assert bits == wrong and not ok and when != fields(times[0])
    clean = [s for s in line.samples]
    for n, b in enumerate(minute_bits(times[1])):
        if n == 5:
            await line.hold(0, 200)          # second 5 is too weak: no pulse
            await line.hold(0, 800)
        else:
            await line.second(b)
        if n == 8:
            break
    # The lost pulse looks like a mark: the piece before it is a bad minute.
    second = await receiver_words(spi)
    assert second is not None and receiver_minute(*second) is None

    # Sigrok reports the wrong parity too. It takes the spikes for pulses, so
    # it gets the waveform without them.
    k = 0
    while k < len(clean):
        n = k
        while n < len(clean) and clean[n] == clean[k]:
            n += 1
        if clean[k] and n - k <= round(24 * MS):
            clean[k:n] = [0] * (n - k)
        k = n
    seen, warnings = sigrok(clean)
    assert seen[0]['Minute parity'] == 'INVALID!'
    assert seen[0]['Hour parity'] == 'OK' and seen[0]['Date parity'] == 'OK'
    assert seen[0]['Hours'] == str(times[0].hour)
    assert seen[0]['Minutes'] != str(times[0].minute)
