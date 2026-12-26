"""More links for the public-draw tests (docs/draw), in the style of
draw_bench.py: JTAG, 1-Wire and Microwire controllers of the library with
partners written from their standards, and the library's SPI and I2C targets
with a bit-banged controller. No partner shares code with the programs."""

import cocotb

from draw_bench import bidir, number, bits, pull_up, ui, SPI_PINS, I2C_PINS
from chameleon import host

# JTAG (IEEE 1149.1).

TCK, TMS, TDI, TDO = bidir(0), bidir(1), bidir(2), ui(3)
JTAG_PINS = (TCK, TMS, TDI, TDO)
JTAG_CHANNELS = {'tck': 0, 'tms': 1, 'tdi': 2, 'tdo': 3}
_NEXT = {   # state: (next with TMS 0, next with TMS 1)
    'reset': ('idle', 'reset'), 'idle': ('idle', 'dr'), 'dr': ('dr-capture', 'ir'),
    'dr-capture': ('dr-shift', 'dr-exit1'), 'dr-shift': ('dr-shift', 'dr-exit1'),
    'dr-exit1': ('dr-pause', 'dr-update'), 'dr-pause': ('dr-pause', 'dr-exit2'),
    'dr-exit2': ('dr-shift', 'dr-update'), 'dr-update': ('idle', 'dr'),
    'ir': ('ir-capture', 'reset'), 'ir-capture': ('ir-shift', 'ir-exit1'),
    'ir-shift': ('ir-shift', 'ir-exit1'), 'ir-exit1': ('ir-pause', 'ir-update'),
    'ir-pause': ('ir-pause', 'ir-exit2'), 'ir-exit2': ('ir-shift', 'ir-update'),
    'ir-update': ('idle', 'dr')}


class JtagLink:
    """programs/jtag on engine 1. A scan is ('ir' or 'dr', bits first bit
    first); all scans go out in one run of TCK, after a reset."""

    def __init__(self, bench, engine=1):
        self.b, self.engine = bench, engine

    async def open(self, mhz=2.0, pins=JTAG_PINS):
        tck, tms, tdi, tdo = pins
        await self.b.load(self.engine, 'jtag/jtag.cham', 1 / (4 * mhz), outs=(tck, tms, tdi),
                          ins=(None, None, None, tdo), autopull=True, autopush=True,
                          push_bits=16, out_base=1, in_base=3)
        await self.b.start(self.engine)
        return self

    async def scans(self, items, reset=True):
        """The TDO bits of every scan."""
        tms, tdi, where = ([1] * 5 + [0], [0] * 6, []) if reset else ([], [], [])
        for kind, data in items:
            head = [1, 1, 0, 0] if kind == 'ir' else [1, 0, 0]
            where.append((len(tms) + len(head), len(data)))
            tms += head + [0] * (len(data) - 1) + [1, 1, 0]
            tdi += [0] * len(head) + list(data) + [0, 0]
        words = host.jtag_words(tms, tdi)
        cocotb.start_soon(self.b.put(self.engine, words))
        got = host.jtag_tdo(await self.b.get(self.engine, len(words)), len(tms))
        await self.b.wait(2)
        return [got[a:a + n] for a, n in where]


async def jtag_tap(b, dev, pins=JTAG_PINS, delay=0.02):
    """A TAP. `dev` has ir_length, ir_capture, reset(), capture(ir) -> bits
    first bit first, and update(ir, bits). Numbers are LSB first."""
    tck, tms, tdi, tdo = pins
    state, ir, shift, level = 'reset', None, [], b.pin(tck)
    dev.reset()
    while True:
        await b.changed.wait()
        now = b.pin(tck)
        if now == level:
            continue
        level = now
        if now:
            if state == 'dr-capture':
                shift = list(dev.capture(ir))
            elif state == 'ir-capture':
                shift = [dev.ir_capture >> k & 1 for k in range(dev.ir_length)]
            elif state in ('dr-shift', 'ir-shift'):
                shift = shift[1:] + [b.pin(tdi)]
            state = _NEXT[state][b.pin(tms)]
            if state == 'reset':
                ir = None
                dev.reset()
        else:
            if state == 'dr-update':
                dev.update(ir, shift)
            elif state == 'ir-update':
                ir = sum(v << k for k, v in enumerate(shift))
            level_out = shift[0] if state in ('dr-shift', 'ir-shift') and shift else 1
            await b.wait(delay)
            b.drive(tdo, level_out)


# 1-Wire. Times are standard speed; run it with a scale of 8 to save time.

DQ = bidir(0)


def crc8(data):
    """The 1-Wire CRC: x^8 + x^5 + x^4 + 1, lowest bit first."""
    crc = 0
    for byte in data:
        for i in range(8):
            crc = crc >> 1 ^ (0x8C if (crc ^ byte >> i) & 1 else 0)
    return crc


def crc16(data):
    """The 1-Wire CRC-16: x^16 + x^15 + x^2 + 1, lowest bit first."""
    crc = 0
    for byte in data:
        for i in range(8):
            crc = crc >> 1 ^ (0xA001 if (crc ^ byte >> i) & 1 else 0)
    return crc


class OneWireLink:
    """programs/onewire_link on engine 1, standard speed. A transaction is a
    list of 'reset', ('write', bytes), ('read', count) and
    ('triplet', direction)."""

    def __init__(self, bench, engine=1):
        self.b, self.engine = bench, engine

    async def open(self, pin=DQ):
        pull_up(self.b, pin)
        await self.b.load(self.engine, 'onewire_link/onewire_controller.cham', 1.0,
                          outs=(pin,), ins=(pin,), in_right=False)
        await self.b.start(self.engine)
        return self

    async def run(self, items):
        """One result per item: present (bool), the bytes seen on the line, or
        the triplet bits (bit, complement, direction)."""
        words = []
        for item in items:
            if item == 'reset':
                words.append(0)
            elif item[0] == 'triplet':
                words.append(0x80 | (3 | item[1] << 2) << 8)
            else:
                data = item[1] if item[0] == 'write' else [0xFF] * item[1]
                words += [8 | byte << 8 for byte in data]
        cocotb.start_soon(self.b.put(self.engine, words))
        got = await self.b.get(self.engine, len(words), timeout=1e6)
        await self.b.wait(100)
        out = []
        for item in items:
            if item == 'reset':
                out.append(got.pop(0) == 1)
            elif item[0] == 'triplet':
                out.append(tuple(bits(got.pop(0), 3)))
            else:
                n = len(item[1]) if item[0] == 'write' else item[1]
                out.append([number(bits(w, 8)[::-1]) for w in got[:n]])
                got = got[n:]
        return out


async def onewire_device(b, protocol, pin=DQ, hold=30):
    """A 1-Wire device. `protocol()` starts a generator after every reset. It
    yields None to listen to a bit, or the bit to send, and gets the bit on
    the line back. It pulls low for `hold` us to send a 0."""
    proto, sending = None, None
    while True:
        await b.until(pin, 1)
        await b.until(pin, 0)
        start = b.us()
        if sending == 0:
            b.drive(pin, 0)
            await b.wait(hold)
            b.drive(pin, None)
        await b.until(pin, 1)
        low = b.us() - start
        if low >= 480:
            await b.wait(30)
            b.drive(pin, 0)
            await b.wait(120)
            b.drive(pin, None)
            proto = protocol()
            sending = next(proto)
        elif proto is not None:
            try:
                sending = proto.send(int(low < 15) if sending is None else sending)
            except StopIteration:
                proto, sending = None, None


def listen(count):
    """For a protocol generator: `yield from listen(n)` gives n bytes."""
    data = []
    for _ in range(count):
        byte = 0
        for i in range(8):
            byte |= (yield None) << i
        data.append(byte)
    return data


def talk(data):
    for byte in data:
        for i in range(8):
            yield byte >> i & 1


# The chip as the device.

class SpiTargetLink:
    """programs/spi_target on engine 1: the host queues one reply per byte."""

    def __init__(self, bench, engine=1):
        self.b, self.engine = bench, engine

    async def open(self, pins=SPI_PINS):
        sck, mosi, miso, cs = pins
        pull_up(self.b, cs)
        self.b.drive(sck, 0)
        self.b.drive(cs, 1)
        await self.b.load(self.engine, 'spi_target/spi_target.cham', 1 / 15, base=0x80,
                          outs=(None, None, miso), ins=(sck, mosi, None, cs),
                          out_right=False, in_right=False, pull_bits=8, autopush=True,
                          push_bits=8, out_base=2, in_base=1)
        await self.b.start(self.engine)
        return self


async def spi_controller(b, data, pins=SPI_PINS, half=2.0, setup=3.0, gap=0.0, cpol=0, cpha=0,
                         active=0):
    """A bit-banged SPI controller. Returns the bytes on MISO."""
    sck, mosi, miso, cs = pins
    got = []
    b.drive(sck, cpol)
    b.drive(cs, active)
    await b.wait(setup)
    for byte in data:
        seen = []
        for bit in bits(byte, 8):
            if cpha:
                b.drive(sck, 1 - cpol)
            b.drive(mosi, bit)
            await b.wait(half)
            seen.append(b.pin(miso))
            b.drive(sck, cpol if cpha else 1 - cpol)
            await b.wait(half)
            if not cpha:
                b.drive(sck, cpol)
        got.append(number(seen))
        await b.wait(gap)
    await b.wait(setup)
    b.drive(cs, 1 - active)
    await b.wait(setup)
    return got


class I2cTargetLink:
    """programs/i2c_target on engine 1, at any 7-bit address: the host changes
    the two words that hold the address, as its README says."""

    def __init__(self, bench, engine=1):
        self.b, self.engine = bench, engine

    async def open(self, address=0x50, pins=I2C_PINS):
        prog = await self.b.load(self.engine, 'i2c_target/i2c_target.cham', 1 / 15, base=0x80,
                                 outs=pins, ins=pins, out_right=False, in_right=False,
                                 pull_bits=8, out_base=1, in_base=1)
        words = list(prog.words)
        for old, new in ((0xA0, address << 1), (0xA1, address << 1 | 1)):
            k, = [k for k, w in enumerate(words) if w >> 27 == 23 and w & 0xFFFF == old]
            words[k] = words[k] & ~0xFFFF | new
        await self.b.spi.write(prog.base, words)
        await self.b.start(self.engine)
        return self

    async def serve(self, dev, counts):
        """Host software: answer with `dev`, an I2cRegs, until cancelled. The
        program tells of a read once, not for each byte, so the host has to
        know how long it is: `counts` has the bytes of each read."""
        counts = list(counts)
        while True:
            word = (await self.b.get(self.engine, 1, timeout=1e9))[0]
            if word == host.I2C_TARGET_READ:
                await self.b.put(self.engine, [dev.send() for _ in range(counts.pop(0))])
            else:
                if word & 0x100:
                    dev.first = True
                dev.wrote(word & 0xFF)


async def i2c_controller(b, ops, pins=I2C_PINS, half=1.5):
    """A bit-banged I2C controller: ops are 'start', 'stop', ('write', byte)
    and ('read', ack). Returns (acked,) and (byte,) results of the bytes."""
    scl, sda = pins
    out = []

    async def clock(level):
        b.drive(sda, None if level else 0)
        await b.wait(half)
        b.drive(scl, None)
        await b.until(scl, 1)
        await b.wait(half)
        seen = b.pin(sda)
        b.drive(scl, 0)
        await b.wait(0.1)
        return seen
    for op in ops:
        if op == 'start':
            b.drive(sda, None)
            await b.wait(half)
            b.drive(scl, None)
            await b.until(scl, 1)
            await b.wait(half)
            b.drive(sda, 0)
            await b.wait(half)
            b.drive(scl, 0)
        elif op == 'stop':
            b.drive(sda, 0)
            await b.wait(half)
            b.drive(scl, None)
            await b.until(scl, 1)
            await b.wait(half)
            b.drive(sda, None)
            await b.wait(half)
        elif op[0] == 'write':
            for bit in bits(op[1], 8):
                await clock(bit)
            out.append(not await clock(1))
        else:
            out.append(number([await clock(1) for _ in range(8)]))
            await clock(0 if op[1] else 1)
    return out
