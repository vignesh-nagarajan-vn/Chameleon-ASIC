"""Second test of demos/usb/firmware, the USB keyboard of the Linux demo, by a
session that has not read the firmware, its first tests or its device model.
Sources: general knowledge of USB 2.0 (chapters 7 to 9) and HID 1.11, and the
README of demos/usb. The bus model is indep_usb.py, written by the second
reader of programs/usb_ls. Loading and key reports go through the demo's own
sim/usb_init.py, the only file of the demo's chip side that was opened.

The host here is made to be awkward in legal ways: it retries, loses ACKs,
gives up in the middle, talks to other devices and resets the bus."""

import importlib.util
import os

import cocotb
from cocotb.triggers import Event, First, Timer, ValueChange

from test import reset
from blind_bench import ROOT, rng
from indep_usb import (ACK, BIT, DATA0, DATA1, IN, NAK, OUT, SETUP, STALL, crossing, data, parse,
                       pid_bits, states, token)

_spec = importlib.util.spec_from_file_location(
    'usb_init', os.path.join(ROOT, 'demos', 'usb', 'sim', 'usb_init.py'))
usb_init = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(usb_init)

GET_STATUS, CLEAR_FEATURE, SET_FEATURE, SET_ADDRESS, GET_DESCRIPTOR = 0, 1, 3, 5, 6
GET_CONFIGURATION, SET_CONFIGURATION, GET_INTERFACE, SET_INTERFACE = 8, 9, 10, 11
GET_REPORT, GET_IDLE, GET_PROTOCOL, SET_REPORT, SET_IDLE, SET_PROTOCOL = 1, 2, 3, 9, 10, 11
PINS = {'J': 1, 'K': 2, '0': 0}         # uio[0] is D-, uio[1] is D+
NAMES = {v: k for k, v in PINS.items()}
PINS['1'] = 3                           # only in the middle of a change, never from the chip


def request(kind, number, value=0, index=0, length=0):
    return bytes([kind, number]) + b''.join(v.to_bytes(2, 'little') for v in (value, index, length))


class Port:
    """The host's port and the cable. The keyboard's resistor pulls D- up, so
    a line that nobody drives is J."""

    def __init__(self, dut, spi, rand):
        self.dut, self.spi, self.rand = dut, spi, rand
        self.mine = None                # the state the host drives
        self.rate, self.jitter = 1.0, 0
        self.skew, self.kind = 0, 'D- first'    # ps between the two lines of a change
        self.changed = Event()
        self.log = []
        self.nak_wait = 30              # bit times before a NAKed packet is sent again
        self.gap = 2.5                  # bit times between the host's packets
        self.answers = []               # response times, in bits
        self._update()
        for sig in (dut.uio_out, dut.uio_oe):
            cocotb.start_soon(self._watch(sig))

    async def _watch(self, sig):
        while True:
            await ValueChange(sig)
            self._update()

    def _update(self):
        oe, out = int(self.dut.uio_oe.value) & 3, int(self.dut.uio_out.value) & 3
        assert oe in (0, 3), 'one line of the pair is driven alone'
        assert not (oe and self.mine), 'the chip and the host drive at the same time'
        state = NAMES[out] if oe else self.mine or 'J'
        self.dut.uio_in.value = PINS[state]
        if not self.log or self.log[-1][1] != state:
            self.log.append((self.now(), state))
            self.changed.set()
            self.changed.clear()

    @staticmethod
    def now():
        return cocotb.utils.get_sim_time('ps')

    async def bits(self, n):
        await Timer(max(1, round(n * BIT)), 'ps')

    async def line(self, line):
        """Drive line states, then let go."""
        start, last = self.now(), 'J'
        for k, s in enumerate(line):
            between = crossing(last, s, self.kind) if self.skew else None
            if between:
                self.mine = between
                self._update()
                await Timer(self.skew, 'ps')
            self.mine = last = s
            self._update()
            edge = start + (k + 1) * BIT / self.rate + self.rand.uniform(-1, 1) * self.jitter
            await Timer(max(1, round(edge - self.now())), 'ps')
        self.mine = None
        self._update()

    async def send(self, bits):
        await self.bits(self.gap)
        await self.line(states(bits))

    async def answer(self):
        """The packet that follows within 18 bit times, or None."""
        eop = self.log[-1][0]           # the J after the host's SE0
        first = len(self.log)
        timer = Timer(round(18 * BIT), 'ps')
        while len(self.log) == first:
            if await First(self.changed.wait(), timer) is timer:
                return None
        begin = self.log[first][0]
        self.answers.append((begin - eop) / BIT)
        while self.log[-1][1] != '0' or len(self.log) == first:
            await self.changed.wait()
        while self.log[-1][1] == '0':
            await self.changed.wait()
        seen, line = self.log[first:], []
        for (t, s), (u, _) in zip(seen, seen[1:]):
            n = (u - t) / BIT
            assert abs((u - begin) / BIT - round((u - begin) / BIT)) * BIT < 25_000, 'late edge'
            line += [s] * round(n)
        # The chip holds J for a bit time and then lets go.
        await self.bits(1.2)
        assert not int(self.dut.uio_oe.value) & 3, 'the chip still drives the line'
        return parse(line + ['J'])

    # Transactions, USB 2.0 section 8.5.

    async def setup(self, addr, req, packet=None):
        await self.send(token(SETUP, addr, 0))
        await self.send(packet or data(DATA0, req))
        return await self.answer()

    async def out(self, addr, endpoint, pid, body, packet=None):
        await self.send(token(OUT, addr, endpoint))
        await self.send(packet or data(pid, body))
        return await self.answer()

    async def poll(self, addr, endpoint, ack=True):
        """One IN transaction."""
        await self.send(token(IN, addr, endpoint))
        got = await self.answer()
        if ack and got and got[0] in (DATA0, DATA1):
            await self.send(pid_bits(ACK))
        return got

    async def in_(self, addr, endpoint=0, ack=True):
        """IN until the device has something else to say than NAK."""
        for _ in range(60):
            got = await self.poll(addr, endpoint, ack)
            if not got or got[0] != NAK:
                return got
            await self.bits(self.nak_wait)
        raise AssertionError('60 times NAK')

    async def okay(self, call, *args):
        for _ in range(60):
            got = await call(*args)
            if not got or got[0] != NAK:
                return got
            await self.bits(self.nak_wait)
        raise AssertionError('60 times NAK')

    # Control transfers, 8.5.3. They return the data, or STALL.

    async def read(self, addr, req, lose=()):
        """`lose` names the data packets whose first ACK gets lost."""
        assert await self.setup(addr, req) == (ACK, None), 'SETUP must be acknowledged'
        want, got, pid, n = int.from_bytes(req[6:8], 'little'), b'', DATA1, 0
        while True:
            answer = await self.in_(addr, ack=n not in lose)
            assert answer, 'no answer to IN'
            if answer[0] == STALL:
                return STALL
            if n in lose:               # the device must send the same again
                again = await self.in_(addr)
                assert again == answer, (again, answer)
            assert answer[0] == pid, 'data toggle'
            assert len(answer[1]) <= 8
            got, pid, n = got + answer[1], pid ^ DATA0 ^ DATA1, n + 1
            if len(answer[1]) < 8 or len(got) >= want:
                break
        assert len(got) <= want, 'more than wLength'
        assert await self.okay(self.out, addr, 0, DATA1, b'') == (ACK, None), 'status stage'
        return got

    async def write(self, addr, req, body=b'', lose=False):
        assert await self.setup(addr, req) == (ACK, None), 'SETUP must be acknowledged'
        pid = DATA1
        for k in range(0, len(body), 8):
            got = await self.okay(self.out, addr, 0, pid, body[k:k + 8])
            if got == (STALL, None):
                return STALL
            assert got == (ACK, None), got
            pid ^= DATA0 ^ DATA1
        got = await self.in_(addr, ack=not lose)
        if got == (STALL, None):
            return STALL
        assert got == (DATA1, b''), got
        if lose:
            assert await self.in_(addr) == (DATA1, b''), 'the status stage again'
        return b''

    def prompt(self):
        """7.1.18: an answer begins 2 to 7.5 bit times after the packet."""
        assert all(2 <= t <= 7.5 for t in self.answers), (min(self.answers), max(self.answers))

    async def bus_reset(self):
        await self.line(['0'] * 200)    # a host holds it for 10 ms or more
        await self.bits(40)


async def plug_in(dut):
    rand = rng('usb keyboard')
    spi = await reset(dut)
    port = Port(dut, spi, rand)
    await usb_init.load(spi)
    await port.bits(10)
    await port.bus_reset()
    return port


async def configure(port, addr):
    assert await port.write(0, request(0, SET_ADDRESS, addr)) == b''
    await port.bits(100)
    assert await port.write(addr, request(0, SET_CONFIGURATION, 1)) == b''


def descriptors(blob):
    out = []
    while blob:
        assert 2 <= blob[0] <= len(blob), 'bLength'
        out.append(blob[:blob[0]])
        blob = blob[blob[0]:]
    return out


def report_bits(blob):
    """Bits of the input and output reports, from HID 1.11 section 6.2.2."""
    size = count = 0
    bits, k = {0x80: 0, 0x90: 0}, 0
    while k < len(blob):
        n = (0, 1, 2, 4)[blob[k] & 3]
        tag, value = blob[k] & 0xFC, int.from_bytes(blob[k + 1:k + 1 + n], 'little')
        if tag == 0x74:
            size = value
        elif tag == 0x94:
            count = value
        elif tag in bits:
            bits[tag] += size * count
        assert tag != 0x84, 'a boot keyboard has no report ID'
        k += 1 + n
    return bits[0x80], bits[0x90]


@cocotb.test()
async def cross_usb_keyboard_enumerate(dut):
    """The way a PC does it: 64 bytes asked at address 0 and dropped after the
    first packet, a reset, an address, all descriptors at several lengths."""
    port = await plug_in(dut)
    get = lambda what, length, index=0: request(0x80, GET_DESCRIPTOR, what, index, length)
    # The first packet only, then the status stage early (8.5.3.1).
    assert await port.setup(0, get(0x100, 64)) == (ACK, None)
    first = await port.in_(0)
    assert first[0] == DATA1 and len(first[1]) == 8 and first[1][7] == 8
    assert await port.okay(port.out, 0, 0, DATA1, b'') == (ACK, None)
    await port.bus_reset()

    addr = port.rand.randrange(1, 128)
    assert await port.write(0, request(0, SET_ADDRESS, addr)) == b''
    await port.bits(100)
    device = await port.read(addr, get(0x100, 18))
    assert len(device) == 18 and device[:2] == b'\x12\x01' and device[:8] == first[1]
    assert device[17] == 1
    assert await port.read(addr, get(0x100, 64)) == device
    assert await port.read(addr, get(0x100, 8)) == device[:8]
    assert await port.read(addr, get(0x100, 3)) == device[:3]

    head = await port.read(addr, get(0x200, 9))
    total = int.from_bytes(head[2:4], 'little')
    whole = await port.read(addr, get(0x200, total))
    assert len(whole) == total and whole[:9] == head
    assert await port.read(addr, get(0x200, 255)) == whole, 'a transfer that ends early'
    config, interface, hid, endpoint = descriptors(whole)
    assert config[1] == 2 and config[4] == 1 and config[7] & 0x80
    assert interface[1] == 4 and interface[4] == 1 and interface[5:8] == b'\x03\x01\x01'
    assert endpoint[1] == 5 and endpoint[2] == 0x81 and endpoint[3] & 3 == 3
    assert int.from_bytes(endpoint[4:6], 'little') == 8
    assert 10 <= endpoint[6], 'a low-speed endpoint is polled every 10 ms at most'
    assert hid[1] == 0x21 and hid[6] == 0x22
    assert await port.read(addr, request(0x81, GET_DESCRIPTOR, 0x2100, 0, 9)) == hid
    size = int.from_bytes(hid[7:9], 'little')
    report = await port.read(addr, request(0x81, GET_DESCRIPTOR, 0x2200, 0, size + 64))
    assert len(report) == size, 'the HID descriptor and the report descriptor disagree'
    assert report_bits(report) == (64, 8)

    languages = await port.read(addr, get(0x300, 255))
    assert languages[1] == 3 and languages[0] == len(languages) >= 4
    language = int.from_bytes(languages[2:4], 'little')
    for index in {device[14], device[15], device[16]} - {0}:
        text = await port.read(addr, get(0x300 | index, 255, language))
        assert text[1] == 3 and text[0] == len(text)
        text[2:].decode('utf-16-le')
    port.prompt()


@cocotb.test()
async def cross_usb_keyboard_requests(dut):
    """Standard and class requests of 9.4 and HID 7.2 in the configured state,
    and requests that must be refused with STALL (9.2.7)."""
    port = await plug_in(dut)
    addr = 42
    assert await port.write(0, request(0, SET_ADDRESS, addr)) == b''
    await port.bits(100)
    assert await port.read(addr, request(0x80, GET_CONFIGURATION, 0, 0, 1)) == b'\0'
    assert await port.write(addr, request(0, SET_CONFIGURATION, 1)) == b''
    assert await port.read(addr, request(0x80, GET_CONFIGURATION, 0, 0, 1)) == b'\1'
    bad = []

    async def check(name, call, want):
        got = await call
        if got != want:
            bad.append((name, got, want))

    await check('status of the device',
                port.read(addr, request(0x80, GET_STATUS, 0, 0, 2)), b'\0\0')
    await check('status of the interface',
                port.read(addr, request(0x81, GET_STATUS, 0, 0, 2)), b'\0\0')
    await check('status of the endpoint',
                port.read(addr, request(0x82, GET_STATUS, 0, 0x81, 2)), b'\0\0')
    await check('idle', port.write(addr, request(0x21, SET_IDLE)), b'')
    await check('report', port.read(addr, request(0xA1, GET_REPORT, 0x100, 0, 8)), bytes(8))
    await check('LEDs', port.write(addr, request(0x21, SET_REPORT, 0x200, 0, 1), b'\2'), b'')
    for name, req in (
            ('unknown string', request(0x80, GET_DESCRIPTOR, 0x3EE, 0x409, 255)),
            ('device qualifier', request(0x80, GET_DESCRIPTOR, 0x600, 0, 10)),
            ('vendor request', request(0xC0, 0x33, 1, 2, 16)),
            ('unknown request', request(0x80, 0x77, 0, 0, 1))):
        await check(name, port.read(addr, req), STALL)
        # A stall of the control endpoint ends with the next SETUP (8.5.3.4).
        await check('after ' + name,
                    port.read(addr, request(0x80, GET_CONFIGURATION, 0, 0, 1)), b'\1')
    await check('configuration 7', port.write(addr, request(0, SET_CONFIGURATION, 7)), STALL)
    await check('still configured',
                port.read(addr, request(0x80, GET_CONFIGURATION, 0, 0, 1)), b'\1')
    assert not bad, bad
    port.prompt()


@cocotb.test()
async def cross_usb_keyboard_get_interface(dut):
    """FV-28. 9.4.4: a configured device returns the setting of an interface,
    0 if there is only one. Only SET_INTERFACE may be refused then (9.4.10)."""
    port = await plug_in(dut)
    await configure(port, 9)
    assert await port.read(9, request(0x81, GET_INTERFACE, 0, 0, 1)) == b'\0'
    assert await port.read(9, request(0x81, GET_INTERFACE, 0, 1, 1)) == STALL


@cocotb.test()
async def cross_usb_keyboard_second_configuration(dut):
    """FV-29. 9.4.3: a descriptor that does not exist is an error. The device
    says that it has one configuration."""
    port = await plug_in(dut)
    assert await port.read(0, request(0x80, GET_DESCRIPTOR, 0x201, 0, 9)) == STALL
    assert len(await port.read(0, request(0x80, GET_DESCRIPTOR, 0x200, 0, 9))) == 9


@cocotb.test()
async def cross_usb_keyboard_unconfigured(dut):
    """FV-30. 9.1.1: before SET_CONFIGURATION only endpoint 0 exists."""
    port = await plug_in(dut)
    assert await port.poll(0, 1) in (None, (STALL, None))
    assert await port.write(0, request(0, SET_CONFIGURATION, 1)) in (b'', STALL)
    await port.bus_reset()
    assert await port.poll(0, 1) in (None, (STALL, None))
    await configure(port, 5)
    assert await port.poll(5, 1) == (NAK, None)


@cocotb.test()
async def cross_usb_keyboard_token_without_data(dut):
    """FV-31. 8.7.2: a device that waits for data gives up after 18 bit times.
    The SETUP that comes after that must be answered. The sweep of the gaps, and
    the same after a lost ACK, was written after the firmware had been read: its
    timeout of 40 bit times lost a packet that began near its end."""
    port = await plug_in(dut)
    get = request(0x80, GET_DESCRIPTOR, 0x100, 0, 8)
    device = await port.read(0, get)
    port.nak_wait = 5
    for pid, gap in zip((SETUP, OUT) * 5, (30, 30, 16, 20, 24, 28, 34, 37, 43, 80)):
        await port.send(token(pid, 0, 0))
        await port.bits(gap)
        assert await port.read(0, get) == device, (pid, gap)
    for gap in (0, 8, 12, 16, 20, 24, 60):
        assert await port.setup(0, get) == (ACK, None)
        assert await port.in_(0, ack=False) == (DATA1, device)
        await port.bits(gap)
        assert await port.setup(0, get) == (ACK, None), gap


@cocotb.test()
async def cross_usb_keyboard_halt(dut):
    """FV-27. 9.4.5: an interrupt endpoint has the halt feature. A halted endpoint
    answers STALL, and clearing it starts again with DATA0."""
    port = await plug_in(dut)
    addr = 9
    await configure(port, addr)
    assert await port.write(addr, request(2, SET_FEATURE, 0, 0x81)) == b''
    assert await port.read(addr, request(0x82, GET_STATUS, 0, 0x81, 2)) == b'\1\0'
    assert await port.poll(addr, 1) == (STALL, None)
    assert await port.write(addr, request(2, CLEAR_FEATURE, 0, 0x81)) == b''
    assert await port.read(addr, request(0x82, GET_STATUS, 0, 0x81, 2)) == b'\0\0'
    assert await port.poll(addr, 1) == (NAK, None)


@cocotb.test()
async def cross_usb_keyboard_protocol(dut):
    """HID 1.11 7.2.5 and 7.2.6: a boot device must have both requests."""
    port = await plug_in(dut)
    await configure(port, 9)
    assert await port.read(9, request(0xA1, GET_PROTOCOL, 0, 0, 1)) == b'\1'
    assert await port.write(9, request(0x21, SET_PROTOCOL, 0)) == b''
    assert await port.read(9, request(0xA1, GET_PROTOCOL, 0, 0, 1)) == b'\0'


@cocotb.test()
async def cross_usb_keyboard_reports(dut):
    """Key reports: NAK when there is none, the same report and toggle until
    the ACK arrives, DATA0 first after each SET_CONFIGURATION."""
    port = await plug_in(dut)
    addr = 77
    await configure(port, addr)
    pid = DATA0
    for n in range(7):
        assert await port.poll(addr, 1) == (NAK, None), n
        report = bytes(port.rand.choice((0, 0xFF, port.rand.randrange(256))) for _ in range(8))
        await usb_init.send_key(port.spi, report)
        await port.bits(60)
        for _ in range(port.rand.choice((0, 1, 3))):    # the ACK gets lost
            assert await port.poll(addr, 1, ack=False) == (pid, report), n
        if n == 2:                      # control traffic between the retries
            assert await port.read(addr, request(0x80, GET_CONFIGURATION, 0, 0, 1)) == b'\1'
        assert await port.poll(addr, 1) == (pid, report), n
        pid ^= DATA0 ^ DATA1
        if n in (2, 4):
            assert await port.write(addr, request(0, SET_CONFIGURATION, 1)) == b''
            pid = DATA0
    assert await port.poll(addr, 1) == (NAK, None)
    port.prompt()


@cocotb.test()
async def cross_usb_keyboard_errors(dut):
    """Lost and broken packets (8.6). A broken packet gets no answer, and the
    retry works. SETUP is always taken, also in the middle of a transfer."""
    port = await plug_in(dut)
    addr = 21
    get = request(0x80, GET_DESCRIPTOR, 0x100, 0, 18)
    # The ACK of the status stage of SET_ADDRESS is lost: the device keeps the
    # old address until it arrives.
    assert await port.write(0, request(0, SET_ADDRESS, addr), lose=True) == b''
    await port.bits(100)
    device = await port.read(addr, get)
    assert await port.read(addr, get, lose=(0, 1, 2)) == device

    broken = data(DATA0, get)
    broken[port.rand.randrange(8, 88)] ^= 1
    assert await port.setup(addr, get, broken) is None, 'a bad CRC16'
    assert await port.read(addr, get) == device
    bad = token(IN, addr, 0)
    bad[-1] ^= 1
    assert await port.setup(addr, get) == (ACK, None)
    await port.send(bad)
    assert await port.answer() is None, 'a bad CRC5'
    bad = token(IN, addr, 0)
    bad[5] ^= 1
    await port.send(bad)
    assert await port.answer() is None, 'bad PID check bits'
    assert await port.in_(addr) == (DATA1, device[:8])
    # A new SETUP in the middle, twice, because its ACK was lost.
    other = request(0x80, GET_CONFIGURATION, 0, 0, 1)
    assert await port.setup(addr, other) == (ACK, None)
    assert await port.read(addr, other) == b'\0'
    # A data packet without a token, and a token whose data never come.
    await port.send(data(DATA0, get))
    assert await port.answer() is None
    assert await port.read(addr, get) == device
    # An OUT data stage sent twice, because the ACK was lost: ACK both (8.6.4).
    led = request(0x21, SET_REPORT, 0x200, 0, 1)
    assert await port.write(addr, request(0, SET_CONFIGURATION, 1)) == b''
    assert await port.setup(addr, led) == (ACK, None)
    for _ in range(2):
        assert await port.okay(port.out, addr, 0, DATA1, b'\1') == (ACK, None)
    assert await port.in_(addr) == (DATA1, b'')


@cocotb.test()
async def cross_usb_keyboard_neighbors(dut):
    """Traffic for others, keep-alives and resets. The host's clock is 0.25 %
    off and its edges move by 40 ns."""
    port = await plug_in(dut)
    port.rate, port.jitter, port.gap = 1.0025, 40_000, 2
    addr = 0x55
    await configure(port, addr)
    get = request(0x80, GET_DESCRIPTOR, 0x100, 0, 18)
    device = await port.read(addr, get)
    keys = b'\0\0\4\0\0\0\0\0'
    await usb_init.send_key(port.spi, keys)
    await port.bits(60)
    for other in (0, 0x54, 0x15, 0x2A):
        assert await port.setup(other, get) is None, hex(other)
        assert await port.poll(other, 0) is None and await port.poll(other, 1) is None
        # Somebody else answers there. That is not for us either.
        await port.send(token(IN, other, 1))
        await port.send(data(DATA0, get))
        await port.send(pid_bits(ACK))
    assert await port.poll(addr, 1, ack=False) == (DATA0, keys), 'an ACK for another device'
    # A low-speed host sends a bare EOP every millisecond.
    assert await port.setup(addr, get) == (ACK, None)
    got = b''
    for pid in (DATA1, DATA0, DATA1):
        await port.bits(3)
        await port.line(['0', '0', 'J'])
        answer = await port.in_(addr)
        assert answer[0] == pid
        got += answer[1]
    assert got == device
    assert await port.okay(port.out, addr, 0, DATA1, b'') == (ACK, None)
    # Back to address 0, not configured.
    port.rate = 0.9975
    await port.bus_reset()
    assert await port.setup(addr, get) is None, 'the old address after a reset'
    assert await port.read(0, get) == device
    assert await port.read(0, request(0x80, GET_CONFIGURATION, 0, 0, 1)) == b'\0'


async def skewed(dut, kind):
    """The two lines of the cable do not change together (7.1.4, TLST): SE0 or
    SE1 of 15 to 205 ns at each change of the data, in one of four ways.
    Written after the firmware had been read, because programs/usb_break had a
    fault here (FV-41)."""
    port = await plug_in(dut)
    addr, port.kind = 37, kind
    await configure(port, addr)
    get = request(0x80, GET_DESCRIPTOR, 0x100, 0, 8)
    device = await port.read(addr, get)
    # Data for another device with the bits of a SYNC and an IN token for us.
    # Whoever takes a short SE0 for the end of the packet looks for a SYNC there.
    inner = [0] * 7 + [1] + token(IN, addr, 0)
    trap = bytes(sum(b << k for k, b in enumerate(inner[i:i + 8])) for i in range(0, 32, 8))
    pid, bad = DATA0, []
    for skew in (15, 30, 60, 120, 205):
        port.skew = skew * 1000
        port.rate = port.rand.uniform(0.9975, 1.0025)
        port.gap = port.rand.uniform(2, 6)
        try:
            assert await port.read(addr, get) == device, 'the descriptor'
            report = bytes(port.rand.choice((0, 0xFF, port.rand.randrange(256))) for _ in range(8))
            await usb_init.send_key(port.spi, report)
            await port.bits(60)
            assert await port.poll(addr, 1) == (pid, report), 'the report'
            pid ^= DATA0 ^ DATA1
            led = request(0x21, SET_REPORT, 0x200, 0, 1)
            assert await port.write(addr, led, port.rand.randbytes(1)) == b'', 'the LEDs'
            for before in (0, port.rand.randrange(1, 5)):
                body = bytes(before) + trap + bytes(4 - before)
                assert await port.setup(addr ^ 0x11, body) is None, 'data for another device'
            port.prompt()
        except AssertionError as e:     # the state of the device is unknown now
            bad.append((skew, str(e).split('\n')[0]))
            break
    assert not bad, (kind, bad)


@cocotb.test()
async def cross_usb_keyboard_skew_dm_first(dut):
    await skewed(dut, 'D- first')


@cocotb.test()
async def cross_usb_keyboard_skew_dp_first(dut):
    await skewed(dut, 'D+ first')


@cocotb.test()
async def cross_usb_keyboard_skew_se0(dut):
    await skewed(dut, 'SE0 at each')


@cocotb.test()
async def cross_usb_keyboard_skew_se1(dut):
    await skewed(dut, 'SE1 at each')
