"""1-Wire controller through the Tiny Tapeout pins (sealed list #8).

The bus model and the devices follow general knowledge of the Maxim 1-Wire
documents: the DS18B20 and DS2431 datasheets (reset, presence and slot
timing) and application notes 187 (ROM search) and 27 (CRC-8). They were not
opened when this was written. sigrok's onewire_link decoder reads the same
line."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'onewire_link'
PROGRAM = os.path.join(ROOT, 'programs', 'onewire_link', 'onewire_controller.cham')
STANDARD, OVERDRIVE = 0x0F00, 0x01E0
ENGINE = 1                        # pin 0 is uio[0]
STEP = 4                          # clocks per bus sample
RATE = CLOCK_HZ / STEP
RISE = 0.3                        # us the pull-up needs to a high level
RESET, TRIPLET = 0, 0x80
PRESENT, ABSENT, SHORTED = 0b01, 0b11, 0b00

# Time windows in us: (standard, overdrive).
T_RSTL, T_RSTH = ((480, 960), (48, 80)), (480, 48)
T_W1L, T_W0L = ((1, 15), (1, 2)), ((60, 120), (6, 16))
T_SLOT, T_REC = (60, 6), (1, 1)
T_RDV = (15, 2)                   # read data valid from the falling edge


def crc8(data):
    crc = 0
    for byte in data:
        for i in range(8):
            fb = (crc ^ (byte >> i)) & 1
            crc = (crc >> 1) ^ (0x8C if fb else 0)
    return crc


def make_rom(family, serial):
    body = [family] + list(serial.to_bytes(6, 'little'))
    return int.from_bytes(bytes(body + [crc8(body)]), 'little')


class Device:
    """A 1-Wire device: ROM commands Read, Skip, Search and Overdrive-Skip,
    then function 0x4E (store three bytes) and 0xBE (send them and a CRC-8).
    `pdh` and `pdl` place the presence pulse; both are (standard, overdrive)."""

    def __init__(self, rom, pdh, pdl, bad_crc=False):
        self.rom, self.pdh, self.pdl, self.bad_crc = rom, pdh, pdl, bad_crc
        self.od, self.low, self.memory = 0, False, [0, 0, 0]
        self.commands = []
        self.line, self.now, self.fell = 1, 0, 0
        self.pull_from = self.pull_to = None
        self.proto = None

    def protocol(self):
        """Yields the bit to send in the next slot (None to listen) and gets
        the slot's bit back."""
        def listen(n):
            v = 0
            for i in range(n):
                v |= (yield None) << i
            return v
        cmd = yield from listen(8)
        self.commands.append(cmd)
        if cmd == 0x33:
            for i in range(64):
                yield (self.rom >> i) & 1
        elif cmd == 0xF0:
            for i in range(64):
                bit = (self.rom >> i) & 1
                yield bit
                yield 1 - bit
                if (yield None) != bit:
                    return
        elif cmd in (0xCC, 0x3C):
            if cmd == 0x3C:
                self.od = 1
            fn = yield from listen(8)
            self.commands.append(fn)
            if fn == 0x4E:
                for k in range(3):
                    self.memory[k] = yield from listen(8)
            elif fn == 0xBE:
                for b in self.memory + [crc8(self.memory) ^ self.bad_crc]:
                    for i in range(8):
                        yield (b >> i) & 1

    def step(self, line):
        """One bus sample; returns True while the device pulls low."""
        us = 1e6 / RATE
        self.now += us
        if self.line and not line:
            self.fell = self.now
            if self.proto is not None:
                if self.sending == 0:        # hold a 0 just until tRDV
                    self.pull_from, self.pull_to = self.now, self.now + T_RDV[self.od]
        elif line and not self.line:
            low = self.now - self.fell
            if low >= (48 if self.od else 480) and not self.low:
                if low >= 480:
                    self.od = 0
                start = self.now + self.pdh[self.od]
                self.pull_from, self.pull_to = start, start + self.pdl[self.od]
                self.proto = self.protocol()
                self.sending = next(self.proto)
                self.skip = True             # the presence pulse is no slot
            elif self.proto is not None:
                if self.skip:
                    self.skip = False
                else:
                    try:
                        self.sending = self.proto.send(int(low < (2 if self.od else 15)))
                    except StopIteration:
                        self.proto = None
        self.line = line
        self.low = self.pull_from is not None and self.pull_from <= self.now < self.pull_to
        return self.low


class Bus:
    """Open-drain line with a pull-up that needs `rise` us to a high level."""

    def __init__(self, dut, devices, rise=RISE):
        self.dut, self.devices, self.rise = dut, devices, round(rise * RATE / 1e6)
        self.short, self.line, self.driven = False, [], []
        dut.uio_in.value = 0xFF

    async def run(self):
        high = self.rise
        while True:
            await ClockCycles(self.dut.clk, STEP, rising=False)
            out, oe = int(self.dut.uio_out.value), int(self.dut.uio_oe.value)
            assert not (oe & 1 and out & 1), 'drove a 1 on an open-drain line'
            level = self.line[-1] if self.line else 1
            pulled = [d.step(level) for d in self.devices]
            if oe & 1 or self.short or any(pulled):
                high = 0
            else:
                high += 1
            now = int(high >= self.rise)
            self.dut.uio_in.value = 0xFE | now
            self.line.append(now)
            self.driven.append(oe & 1)


def slots(n, data):
    return n | data << 8


async def set_speed(spi, prog, div):
    await spi.write(host.engine_addr(ENGINE, host.CONTROL), [host.CTRL_STOP])
    await spi.write(host.engine_addr(ENGINE, host.CFG0),
                    host.cfg_words(prog.config(), div, in_right=False))
    await spi.write(host.engine_addr(ENGINE, host.CONTROL), [host.CTRL_START])


async def start(dut, devices, div):
    spi = await reset(dut)
    bus = Bus(dut, devices)
    prog = asm.assemble_file(PROGRAM)[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.xbar_in_addr(ENGINE), [host.input_selects([host.in_pin_uio(0)])])
    await set_speed(spi, prog, div)
    task = cocotb.start_soon(bus.run())
    return spi, bus, prog, task


async def transact(spi, words):
    """Keep the TX FIFO filled so that words run back to back; returns the
    reply to each word."""
    todo, got = list(words), []
    while len(got) < len(words):
        status = (await spi.read(host.engine_addr(ENGINE, host.FIFO_STATUS)))[0]
        room, ready = 2 - (status & 3), (status >> 2) & 3
        if ready:
            got += await spi.read(host.engine_addr(ENGINE, host.RX_FIFO), ready)
        if room and todo:
            await spi.write(host.engine_addr(ENGINE, host.TX_FIFO), todo[:room])
            todo = todo[room:]
        await ClockCycles(spi.dut.clk, 60)
    return got


def lsb_first(word, n):
    """Reply of n slots as a number, first slot in bit 0."""
    return sum(((word >> (n - 1 - i)) & 1) << i for i in range(n))


def bits_of(value, n):
    return [(value >> i) & 1 for i in range(n)]


def pulses(driven):
    """(start, length) in us of every time the chip pulls the line low."""
    edges = [k for k in range(1, len(driven)) if driven[k] != driven[k - 1]]
    assert len(edges) % 2 == 0
    return [(a * 1e6 / RATE, (b - a) * 1e6 / RATE) for a, b in zip(edges[::2], edges[1::2])]


def check_timing(bus, od, begin=0):
    """1-Wire limits on what the chip itself drives, at one speed."""
    p = pulses(bus.driven[begin:])
    for (t, low), (after, _) in zip(p, p[1:] + [(None, 0)]):
        rst = low >= T_RSTL[od][0]
        if rst:
            assert low <= T_RSTL[od][1], low
            assert after is None or after - t - low >= T_RSTH[od], after - t - low
        else:
            assert any(a <= low < b for a, b in (T_W1L[od], T_W0L[od])), low
            if after is not None:
                assert after - t >= T_SLOT[od] and \
                    after - t - low - RISE >= T_REC[od]
    return p


def decoded(line, overdrive='no'):
    """The decoder's (presence flags and bits, warnings)."""
    opts = {'overdrive': overdrive}
    data = [d for _, _, d in oracle.decode(SIGROK_ID, line, RATE, {'owr': 0}, opts)]
    ann = oracle.decode(SIGROK_ID, line, RATE, {'owr': 0}, opts, annotations=True)
    return data, [t[0] for _, _, (a, t) in ann if a == 1], [t[0] for _, _, (a, t) in ann if a == 4]


def expect(*items):
    """('R', present) and (value, n) items as the decoder's output."""
    out = []
    for a, b in items:
        out += [['RESET/PRESENCE', b]] if a == 'R' else [['BIT', x] for x in bits_of(a, b)]
    return out


@cocotb.test(skip=oracle is None)
async def chip_onewire_standard(dut):
    """Reset, Read ROM and the family code at standard speed. The presence
    pulse is at the early corner: 15 us after the reset, 60 us long."""
    dev = Device(make_rom(0x28, 0x123456789A), (15, 2), (60.5, 8.2))
    spi, bus, _, task = await start(dut, [dev], STANDARD)
    got = await transact(spi, [RESET, slots(8, 0x33), slots(8, 0xFF)])
    await ClockCycles(dut.clk, 600)
    task.cancel()
    assert got[0] == PRESENT
    assert lsb_first(got[1], 8) == 0x33 and lsb_first(got[2], 8) == 0x28, got
    p = check_timing(bus, 0)
    assert len(p) == 17
    data, warnings, _ = decoded(bus.line)
    assert data == expect(('R', True), (0x33, 8), (0x28, 8)), data
    assert warnings == [], warnings


@cocotb.test(skip=oracle is None)
async def chip_onewire_overdrive(dut):
    """Overdrive-Skip at standard speed, then the rest at overdrive speed:
    random data written and read back with a CRC-8, a ROM search among two
    devices, an empty bus and a shorted bus."""
    rng = random.Random(8)
    roms = [make_rom(0x2D, 0xA5), make_rom(0x3D, 0xA1)]   # bit 4 is the first to differ
    devs = [Device(roms[0], (59, 5.8), (61, 8.5)), Device(roms[1], (20, 3), (100, 20))]
    spi, bus, prog, task = await start(dut, devs, STANDARD)
    got = await transact(spi, [RESET, slots(8, 0x3C)])
    assert got[0] == PRESENT and lsb_first(got[1], 8) == 0x3C
    await ClockCycles(dut.clk, 60)
    check_timing(bus, 0)
    begin = len(bus.line)
    await set_speed(spi, prog, OVERDRIVE)

    data = [rng.randrange(256) for _ in range(3)]
    packed = data[0] | data[1] << 8 | data[2] << 16
    got = await transact(spi, [slots(8, 0x4E), slots(24, packed),
                               RESET, slots(16, 0xBECC), slots(24, 0xFFFFFF), slots(8, 0xFF)])
    assert lsb_first(got[1], 24) == packed
    assert got[2] == PRESENT
    assert devs[0].memory == devs[1].memory == data
    assert lsb_first(got[4], 24) == packed and lsb_first(got[5], 8) == crc8(data)

    # Search: 6 triplets, choosing 1 and then 0 where the devices differ.
    path = {}
    for choice in (1, 0):
        got = await transact(spi, [RESET, slots(8, 0xF0)] + [
            slots(TRIPLET, 0b011 | choice << 2)] * 6)
        path[choice] = got[2:]
        want = roms[0 if (roms[0] >> 4) & 1 == choice else 1]
        for i, w in enumerate(got[2:]):
            bit = (want >> i) & 1
            pair = 0 if i == 4 else bit << 1 | 1 - bit
            assert w == pair << 1 | bit, (i, bin(w))

    bus.devices = []
    got = await transact(spi, [RESET, slots(TRIPLET, 0b011)])
    assert got == [ABSENT, 0b111], got          # nobody answers: writes a 1
    end = len(bus.line)
    bus.short = True
    assert await transact(spi, [RESET]) == [SHORTED]
    bus.short = False
    assert await transact(spi, [RESET]) == [ABSENT]
    await ClockCycles(dut.clk, 600)
    task.cancel()
    check_timing(bus, 1, begin)

    out, warnings, speed = decoded(bus.line[:end])
    want = expect(('R', True), (0x3C, 8), (0x4E, 8), (packed, 24), ('R', True), (0xBECC, 16),
                  (packed, 24), (crc8(data), 8))
    for choice in (1, 0):
        want += expect(('R', True), (0xF0, 8))
        for w in path[choice]:
            want += expect((lsb_first(w, 3), 3))
    want += expect(('R', False), (0b111, 3))
    assert out == want
    assert warnings == [] and speed == ['Entering overdrive mode'], (warnings, speed)


@cocotb.test(skip=oracle is None)
async def chip_onewire_negative(dut):
    """Faults that must show: a device that sends a wrong CRC-8, one low
    pulse stretched on the recorded line, and a slot cut short."""
    dev = Device(make_rom(0x2D, 5), (30, 4), (100, 12), bad_crc=True)
    dev.od = 1
    spi, bus, _, task = await start(dut, [dev], OVERDRIVE)
    got = await transact(spi, [RESET, slots(16, 0xBECC), slots(24, 0xFFFFFF), slots(8, 0xFF)])
    await ClockCycles(dut.clk, 600)
    task.cancel()
    data = lsb_first(got[2], 24).to_bytes(3, 'little')
    assert crc8(data) != lsb_first(got[3], 8), 'the bad CRC must not match'

    line = list(bus.line)
    good, warnings, _ = decoded(line, 'yes')
    assert good[:17] == expect(('R', True), (0xBECC, 16)) and warnings == []
    falls = [k for k in range(1, len(line)) if line[k - 1] and not line[k]]
    third = falls[2 + 2]          # reset, presence, then slots: bit 2 is a 1
    stretched = list(line)
    stretched[third:third + round(7 * RATE / 1e6)] = [0] * round(7 * RATE / 1e6)
    bad, _, _ = decoded(stretched, 'yes')
    assert bad != good and bad[3] == ['BIT', 0] and good[3] == ['BIT', 1]
    # Cut 6 us out of the high half of that slot: the decoder warns.
    rise = line.index(1, third)
    short = line[:rise + 15] + line[rise + 15 + round(6 * RATE / 1e6):]
    _, warnings, _ = decoded(short, 'yes')
    assert 'Time slot not long enough' in warnings, warnings
