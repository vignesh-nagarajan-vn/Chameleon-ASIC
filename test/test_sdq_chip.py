"""TI SDQ host and device through the Tiny Tapeout pins (sealed list #20).
The host (engine 1) is on uio[0], the device (engine 2) on uio[1]. Both are
open drain; the test bench is the wire with its pull-up. The host and device
models here are written from the bq26100 datasheet (SLUS696C, section 6.6)
and use the ends of its timing ranges.

One test runs at the datasheet's rate. The others run 15 times faster: the
engine divider and the rate given to sigrok change by the same factor."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'sdq'
HOST, DEV = 1, 2
DEV_BASE = 0x100
RESET = 0x100
PRESENT, NONE, STUCK = 0x101, 0x103, 0x100
SLOT = 75                         # us, the host's bit slot


def crc8(data):
    """x^8 + x^5 + x^4 + 1, bit 0 first: the last byte of a device ID."""
    crc = 0
    for byte in data:
        for k in range(8):
            mix = (crc ^ byte >> k) & 1
            crc = crc >> 1 ^ (0x8C if mix else 0)
    return crc


def make_id(rng):
    body = [0x09] + [rng.randrange(256) for _ in range(6)]
    return body + [crc8(body)]


class Bus:
    """The SDQ line, one sample per clock. `pulls` holds the models that pull
    it low. `scale` is how many times faster than the datasheet it runs."""

    def __init__(self, dut, scale):
        self.dut, self.us = dut, 60 // scale
        self.pulls = set()
        self.line = 1
        self.samples, self.host_oe, self.dev_oe = [], [], []
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        while True:
            await FallingEdge(self.dut.clk)
            out, oe = int(self.dut.uio_out.value), int(self.dut.uio_oe.value)
            assert not out & oe & 3, 'drove a 1 on an open-drain line'
            self.line = 0 if oe & 3 or self.pulls else 1
            self.dut.uio_in.value = 3 * self.line
            self.samples.append(self.line)
            self.host_oe.append(oe & 1)
            self.dev_oe.append(oe >> 1 & 1)

    async def wait_us(self, us):
        await ClockCycles(self.dut.clk, round(us * self.us), rising=False)

    async def until(self, level, us=None):
        """Wait for a level. Returns the time in us, or None after `us`."""
        n = 0
        while self.line != level:
            await FallingEdge(self.dut.clk)
            n += 1
            if us is not None and n >= us * self.us:
                return None
        return n / self.us

    async def pull(self, who, us):
        self.pulls.add(who)
        await self.wait_us(us)
        self.pulls.discard(who)

    def lows(self, samples=None):
        """(start, length) of every low, in us."""
        s = self.samples if samples is None else samples
        out, begin = [], None
        for k in range(1, len(s)):
            if s[k - 1] and not s[k]:
                begin = k
            elif s[k] and not s[k - 1] and begin is not None:
                out.append((begin / self.us, (k - begin) / self.us))
        return out


async def start(dut, scale, use_host=True, ident=None):
    spi = await reset(dut)
    dut.uio_in.value = 3
    folder = os.path.join(ROOT, 'programs', 'sdq')
    pin = host.src_engine(DEV, 0)
    await spi.write(host.xbar_bidir_addr(1), [host.route(pin, pin)])
    await spi.write(host.xbar_in_addr(HOST), [host.input_selects([host.in_pin_uio(0)])])
    await spi.write(host.xbar_in_addr(DEV), [host.input_selects([host.in_pin_uio(1)])])
    go = []
    if use_host:
        prog = asm.assemble_file(os.path.join(folder, 'sdq_host.cham'))[0]
        go.append((HOST, prog))
    if ident:
        prog = asm.assemble_file(os.path.join(folder, 'sdq_device.cham'), base=DEV_BASE)[0]
        go.append((DEV, prog))
    for engine, prog in go:
        await spi.write(prog.base, prog.words)
        if engine == DEV:
            await spi.write(prog.labels['id'],
                            [int.from_bytes(bytes(ident[k:k + 4]), 'little') for k in (0, 4)])
        await spi.write(host.engine_addr(engine, host.CFG0),
                        host.cfg_words(prog.config(), round(0xF00 / scale)))
        await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])
    return spi, Bus(dut, scale)


async def exchange(spi, words):
    """Send TX words to the host engine, two ahead, and return the replies."""
    todo, got = list(words), []
    fifo = host.engine_addr(HOST, host.FIFO_STATUS)
    while len(got) < len(words):
        status = (await spi.read(fifo))[0]
        ahead = len(words) - len(todo) - len(got)
        n = min(2 - (status & 3), len(todo), 3 - ahead)
        if n > 0:
            await spi.write(host.engine_addr(HOST, host.TX_FIFO), todo[:n])
            todo = todo[n:]
        n = status >> 2 & 3
        if n:
            got += await spi.read(host.engine_addr(HOST, host.RX_FIFO), n)
    return got


async def device_model(bus, ident, delay, presence, hold):
    """A bq26100 that answers Read ID. It holds a read 0 until `hold` us
    after the slot began. Written bits must not change from 15 to 60 us."""
    while True:
        await bus.until(0)
        if await bus.until(1, 300) is not None:
            continue
        low = await bus.until(1)
        assert low + 300 >= 480, 'reset too short'
        await bus.wait_us(delay)
        await bus.pull('dev', presence)
        command = 0
        for k in range(8):
            await bus.until(1)
            await bus.until(0)
            await bus.wait_us(15)
            bit = bus.line
            for _ in range(9):
                await bus.wait_us(5)
                assert bus.line == bit, 'data moved between 15 and 60 us'
            command |= bit << k
        assert command == 0x33, hex(command)
        for k in range(64):
            await bus.until(1)
            await bus.until(0)
            if not ident[k // 8] >> k % 8 & 1:
                await bus.pull('dev', hold)


def check_host_timing(bus):
    """Section 6.6 on the host's own pulls."""
    lows = bus.lows([1 - v for v in bus.host_oe])
    tol = 1.5 / bus.us                    # the divider moves an edge by a slot
    for (at, low), nxt in zip(lows, lows[1:] + [None]):
        assert 1 <= low <= 13 or 60 <= low <= 120 or low >= 480, low
        if nxt is None:
            continue
        if low >= 480:
            assert nxt[0] - at - low >= 480 - tol, 'reset high time'
        else:
            assert nxt[0] - at >= 60, 'slot'
            assert nxt[0] - at - low >= 1, 'recovery'
    return lows


def decoded(bus, samples=None):
    """The bytes sigrok reads, with 'break' for each low over 90 us."""
    s = bus.samples if samples is None else samples
    rate = 1e6 / SLOT * (60 / bus.us) * CLOCK_HZ / 60e6
    out = oracle.decode(SIGROK_ID, s, CLOCK_HZ, {'sdq': 0}, {'bitrate': rate},
                        annotations=True)
    return ['break' if kind == 2 else int(texts[-1], 16)
            for _, _, (kind, texts) in out if kind]


@cocotb.test(skip=oracle is None)
async def chip_sdq_nominal_rate(dut):
    """Host and device engines on one line at the datasheet's rate."""
    ident = make_id(random.Random(1))
    spi, bus = await start(dut, 1, ident=ident)
    assert await exchange(spi, [RESET, 0x33]) == [PRESENT, 0x33]
    bus.task.cancel()
    assert decoded(bus) == ['break', 'break', 0x33]
    check_host_timing(bus)
    rst, pres = bus.lows()[:2]            # the device's presence pulse
    assert 15 <= pres[0] - rst[0] - rst[1] <= 60 and 60 <= pres[1] <= 240, pres


@cocotb.test(skip=oracle is None)
async def chip_sdq_host(dut):
    """The host reads IDs from device models at the ends of the ranges."""
    rng = random.Random(20)
    spi, bus = await start(dut, 15)
    for delay, presence, hold in ((15, 240, 60), (60, 100, 15.4)):
        ident = make_id(rng)
        device = cocotb.start_soon(device_model(bus, ident, delay, presence, hold))
        begin = len(bus.samples)
        got = await exchange(spi, [RESET, 0x33] + [0xFF] * 8)
        assert got == [PRESENT, 0x33] + ident, [hex(g) for g in got]
        assert crc8(got[2:9]) == got[9]
        device.cancel()
        if hold > SLOT / 2:       # sigrok reads a low under half a slot as 1
            assert decoded(bus, bus.samples[begin:]) == ['break', 'break', 0x33] + ident
    # The shortest presence pulse, at both ends of its delay.
    for delay in (15, 60):
        device = cocotb.start_soon(device_model(bus, ident, delay, 60, 20))
        assert await exchange(spi, [RESET]) == [PRESENT]
        device.cancel()
    # Written bytes with nobody else on the line, back to back.
    data = [0x00, 0xFF, 0xA5, 0x01, 0x80]
    begin = len(bus.samples)
    assert await exchange(spi, data) == data
    bus.task.cancel()
    assert decoded(bus, bus.samples[begin:]) == data
    check_host_timing(bus)


async def write_byte(bus, byte, one, zero, slot):
    for k in range(8):
        low = one if byte >> k & 1 else zero
        await bus.pull('host', low)
        await bus.wait_us(slot - low)


async def read_byte(bus, low, slot):
    value = 0
    for k in range(8):
        await bus.pull('host', low)
        await bus.wait_us(15 - low)       # data are valid at 15 us
        value |= bus.line << k
        await bus.wait_us(slot - 15)
        assert bus.line, 'device still low at the end of the slot'
    return value


async def reset_bus(bus, low=480):
    """Reset pulse; checks the presence pulse. Leaves 480 us high."""
    await bus.pull('host', low)
    await FallingEdge(bus.dut.clk)
    delay = await bus.until(0, 61)
    assert delay is not None and delay >= 15, delay
    pulse = await bus.until(1, 241)
    assert pulse is not None and pulse >= 60, pulse
    await bus.wait_us(480 - delay - pulse)


@cocotb.test(skip=oracle is None)
async def chip_sdq_device(dut):
    """The device engine against a host model at the ends of the ranges."""
    rng = random.Random(21)
    ident = make_id(rng)
    spi, bus = await start(dut, 15, use_host=False, ident=ident)
    await bus.wait_us(50)
    rx = host.engine_addr(DEV, host.RX_FIFO)
    expect = []

    # Read ID with short and with long low times, fast and slow slots.
    for one, zero, slot, count in ((3, 60, 64, 8), (13, 110, 120, 3)):
        await reset_bus(bus)
        await write_byte(bus, 0x33, one, zero, slot)
        got = [await read_byte(bus, one, max(slot, 62)) for _ in range(count)]
        assert got == ident[:count], [hex(g) for g in got]
        expect += ['break', 'break', 0x33] + ident if zero < 90 else []
        if zero < 90:
            fast = list(bus.samples)
    assert decoded(bus, fast) == expect
    # A 0 from the device: valid until 15 us, off the line by 60 us.
    held = [low for (_, low), bit in zip(bus.lows(fast)[10:], range(64))
            if not ident[bit // 8] >> bit % 8 & 1]
    assert held and all(15 <= low <= 60 for low in held), held

    # Skip ID, then bytes for the host. A reset in the middle of a byte.
    begin = len(bus.samples) - 2
    await reset_bus(bus, 960)
    data = [rng.randrange(256) for _ in range(2)]
    for byte in [0xCC] + data:
        await write_byte(bus, byte, 6, 65, 70)
    assert await spi.read(rx, 2) == data
    await bus.pull('host', 6)
    await bus.wait_us(64)
    await reset_bus(bus)
    for byte in (0xCC, 0x5A):
        await write_byte(bus, byte, 6, 65, 70)
    await bus.wait_us(20)
    assert await spi.read(rx) == [0x5A]
    assert decoded(bus, bus.samples[begin:]) == \
        ['break', 'break', 0xCC] + data + ['break', 'break', 0xCC, 0x5A]

    # Match ID is not built: the device stays off the line until a reset,
    # also when the reset comes during a read of the ID.
    await reset_bus(bus)
    await write_byte(bus, 0x55, 6, 65, 70)
    begin = len(bus.samples)
    await write_byte(bus, 0x33, 6, 65, 70)
    assert not any(bus.dev_oe[begin:])
    await reset_bus(bus)
    await write_byte(bus, 0x33, 6, 65, 70)
    assert await read_byte(bus, 6, 70) == ident[0]
    await reset_bus(bus)
    await write_byte(bus, 0x33, 6, 65, 70)
    assert await read_byte(bus, 6, 70) == ident[0]
    bus.task.cancel()
    status = (await spi.read(host.engine_addr(DEV, host.FIFO_STATUS)))[0]
    assert status >> 2 & 3 == 0


@cocotb.test(skip=oracle is None)
async def chip_sdq_negative(dut):
    """No device, a line held low, a bit error and a device that lets go of
    its data too early are all reported."""
    spi, bus = await start(dut, 15)
    assert await exchange(spi, [RESET]) == [NONE]
    bus.pulls.add('short')
    assert await exchange(spi, [RESET]) == [STUCK]
    bus.pulls.discard('short')
    await bus.wait_us(5)
    assert decoded(bus) == ['break', 'break']

    ident = make_id(random.Random(5))
    begin = len(bus.samples)
    device = cocotb.start_soon(device_model(bus, ident, 30, 120, 50))
    got = await exchange(spi, [RESET, 0x33] + [0xFF] * 8)
    device.cancel()
    good = bus.samples[begin:]
    assert decoded(bus, good) == ['break', 'break', 0x33] + ident
    # Shorten one 0 of the third ID byte to a 1 on the recorded line.
    bit = next(k for k in range(8) if not ident[2] >> k & 1)
    at, low = bus.lows(good)[2 + 8 + 16 + bit]
    bad = list(good)
    for k in range(round((at + 6) * bus.us), round((at + low) * bus.us) + 1):
        bad[k] = 1
    read = decoded(bus, bad)[3:]
    assert read[2] == ident[2] | 1 << bit
    assert crc8(read[:7]) != read[7], 'the CRC missed a flipped bit'

    # Data must be valid until 15 us. This device releases at 9 us.
    device = cocotb.start_soon(device_model(bus, ident, 30, 120, 9))
    got = await exchange(spi, [RESET, 0x33] + [0xFF] * 2)
    device.cancel()
    bus.task.cancel()
    assert got[2:] == [0xFF] * 2 != ident[:2]
