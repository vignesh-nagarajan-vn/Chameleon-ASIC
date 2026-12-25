"""Breakpoints in a USB low-speed cable (programs/usb_break) through the chip
pins.

The chip has two cables: a computer on uio[1:0] and a device on uio[3:2]. Both
partners work on packets from demos/usb/usbsim/link.py, which was written from
the USB 2.0 specification without the chip's lane code. sigrok's usb_packet
decoder reads both cables.
"""

import os
import random
import sys

import cocotb
from cocotb.triggers import Event, First, Timer, ValueChange

from test import reset, ROOT, oracle, IRQ
from chameleon import asm, host, usbbreak

sys.path.insert(0, os.path.join(ROOT, 'demos', 'usb'))
from usbsim import device, hostctl, link  # noqa: E402

BIT = 2_000_000 / 3                     # ps
SETTLE = 3_000                          # ps. With the delays of the layout the four
                                        # outputs of a cable do not switch as one
PROGRAM = os.path.join(ROOT, 'programs', 'usb_break', 'usb_break.cham')
CODES = {link.J: 1, link.K: 2, link.SE0: 0}     # D- is the lower line
STATES = {v: k for k, v in CODES.items()}


class Port:
    """The far end of one cable. Nobody drives: J, from the resistor."""

    def __init__(self, bench, shift, name):
        self.bench, self.shift, self.name = bench, shift, name
        self.mine, self.level, self.since = None, 1, 0
        self.log, self.changed = [(0, 1)], Event()
        self.chip = False

    def see(self, oe, out):
        oe, out = oe >> self.shift & 3, out >> self.shift & 3
        assert oe in (0, 3), 'one line of the pair is driven alone'
        assert not (oe and self.mine is not None), 'both ends drive the cable of the %s: %s' % (
            self.name, [(who, p if p == 'reset' else link.describe(p) if isinstance(p, list) else p)
                        for who, p in self.bench.trace[-12:]])
        self.chip = bool(oe)
        level = out if oe else 1 if self.mine is None else self.mine
        assert level != 3
        if level != self.level:
            self.level = level
            self.log.append((now(), level))
            self.changed.set()
            self.changed.clear()
        return level << self.shift

    async def send(self, packet, spoil=None):
        """A packet, or with `spoil` one whose bit time `spoil` is turned."""
        line = [CODES[s] for s in link.encode(packet)]
        if spoil is not None:
            line[spoil] ^= 3
        start = now()
        for k, level in enumerate(line):
            self.mine = level
            self.bench.update()
            await Timer(round(start + (k + 1) * BIT) - now(), 'ps')
        self.mine = None
        self.bench.update()

    async def packet(self, bits=None):
        """The next packet from the chip as (packet, error), 'reset' or
        'alive' (an end of packet alone); None if `bits` bit times pass."""
        timer = Timer(round(bits * BIT), 'ps') if bits else None
        while self.level == 1:
            first = len(self.log)
            if timer is None:
                await self.changed.wait()
            elif await First(self.changed.wait(), timer) is timer:
                return None
        first = len(self.log) - 1
        while self.level != 0:
            await self.changed.wait()
        ended = now()
        while self.level == 0:
            await self.changed.wait()
        if now() - ended > 2_500_000:
            return 'reset'
        assert abs((now() - ended) / BIT - 2) < .1, 'an end of packet of 2 bits'
        if len(self.log) - first == 2:
            return 'alive'
        line = []
        begin = self.log[first][0]
        for (t, level), (u, _) in zip(self.log[first:], self.log[first + 1:]):
            assert abs((t - begin) / BIT - round((t - begin) / BIT)) < .04, 'an edge off its place'
            line += [STATES[level]] * round((u - t) / BIT)
        return link.decode(line)


def now():
    return cocotb.utils.get_sim_time('ps')


class Bench:
    def __init__(self, dut, spi, gadget):
        self.dut, self.spi, self.gadget = dut, spi, gadget
        self.pc, self.dev = Port(self, 0, 'computer'), Port(self, 2, 'device')
        self.programs = asm.assemble_file(PROGRAM)
        self.down = next(p for p in self.programs if p.name == 'usb_break_down')
        self.trace, self.last_heard, self.longest_quiet = [], 0, 0
        self.spoil_reply = lambda reply: None    # a bit time to turn, per reply
        self.deaf = lambda packet: False         # the device misses this packet
        self.computer = hostctl.Host(self, nak_limit=60, retries=4)
        self.last_error = None

    def look(self):
        self.driven = int(self.dut.uio_oe.value), int(self.dut.uio_out.value)
        self.update()

    def update(self):
        oe, out = self.driven
        self.dut.uio_in.value = self.pc.see(oe, out) | self.dev.see(oe, out)

    async def _watch(self, signal):
        while True:
            await ValueChange(signal)
            await Timer(SETTLE, 'ps')
            self.look()

    async def start(self):
        self.look()
        cocotb.start_soon(self._watch(self.dut.uio_out))
        cocotb.start_soon(self._watch(self.dut.uio_oe))
        for address, words in usbbreak.setup(self.programs):
            await self.spi.write(address, words)
        await Timer(10, 'us')                   # the engines arm their lanes
        self.last_heard = now()
        cocotb.start_soon(self._device())

    async def _device(self):
        while True:
            got = await self.dev.packet()
            self.longest_quiet = max(self.longest_quiet, now() - self.last_heard)
            self.last_heard = now()
            if got == 'alive':
                continue
            if got == 'reset':
                self.trace.append(('chip', 'reset'))
                self.gadget.reset()
                continue
            packet, error = got
            assert not error, 'the device got a bad packet: %s' % error
            self.trace.append(('chip', packet))
            if self.deaf(packet):
                continue
            reply = self.gadget.receive(packet)
            if reply is not None:
                await Timer(round(4 * BIT), 'ps')
                self.trace.append(('device', reply))
                await self.dev.send(reply, self.spoil_reply(reply))

    # What usbsim.hostctl.Host needs
    async def turn(self):
        while self.pc.chip or self.pc.level != 1:
            await Timer(round(BIT / 4), 'ps')
        await Timer(round(2 * BIT), 'ps')

    async def send(self, packet):
        await self.turn()
        self.trace.append(('computer', packet))
        await self.pc.send(packet)

    async def receive(self, timeout_bits=18):
        got = await self.pc.packet(timeout_bits)
        assert got not in ('reset', 'alive')
        packet, self.last_error = got or (None, 'timeout')
        self.trace.append(('chip up', packet or self.last_error))
        assert self.last_error in (None, 'timeout'), self.last_error
        return packet

    async def reset(self):
        await self.turn()
        self.pc.mine = 0
        self.update()
        await Timer(round(40 * BIT), 'ps')      # a real one lasts 10 ms
        self.pc.mine = None
        self.update()
        await Timer(round(8 * BIT), 'ps')

    # The host's side
    def held(self):
        return str(self.dut.uo_out.value)[7 - IRQ] == '1'

    async def arm(self, base, words):
        for address, part in usbbreak.writes(base, words):
            await self.spi.write(address, part)

    async def report(self):
        words = await self.spi.read(usbbreak.REPORT, 10)
        return bytes(w & 0xFF for w in words[2:2 + words[1]])

    async def release(self):
        for address, words in usbbreak.release():
            await self.spi.write(address, words)

    async def poll(self, address, times, wait=30):
        """Up to `times` polls of endpoint 1; the first report, or None."""
        for _ in range(times):
            report = await self.computer.interrupt_in(address, 1)
            if report is not None:
                return report
            await Timer(round(wait * BIT), 'ps')

    def sigrok(self, port):
        """(kind, name, payload) of each packet on a cable, by sigrok."""
        samples, step = [], BIT / 8
        ends = port.log[1:] + [(now(), None)]
        for (t, level), (u, _) in zip(port.log, ends):
            n = round(u / step) - round(t / step)
            samples += [level >> 1 | (level & 1) << 1] * min(n, 400)
        line = oracle.decode('usb_signalling', samples, 12e6, {'dp': 0, 'dm': 1},
                             {'signalling': 'low-speed'})
        found = [p for _, _, p in oracle.decode_stacked('usb_packet', line,
                                                        {'signalling': 'low-speed'})]
        assert not [p for p in found if 'ERROR' in p[0]], port.name
        return [p[1] for p in found if p[0] == 'PACKET']


async def bench(dut, configure=True, gadget=None):
    gadget = gadget or device.Keyboard()
    b = Bench(dut, await reset(dut), gadget)
    await b.start()
    if configure:
        await b.reset()
        await b.computer.control(0, hostctl.request(0, 5, 9, 0, 0))
        await b.computer.control(9, hostctl.request(0, 9, 1, 0, 0))
    return b


def data_of(packets):
    return [bytes(p[2][2]) for p in packets if p[0] == 'DATA']


@cocotb.test()
async def chip_usb_break_passes_everything(dut):
    """No breakpoint: the computer finds the keyboard, not the chip."""
    b = await bench(dut, configure=False)
    info = await b.computer.enumerate(new_address=77)
    assert info['device'] == device.DEVICE_DESCRIPTOR
    assert info['config'] == device.CONFIG_DESCRIPTOR
    assert info['strings'] == device.STRINGS
    assert ('chip', 'reset') in b.trace and b.gadget.address == 77
    await b.computer.control(77, hostctl.request(0, 9, 1, 0, 0))
    await b.computer.control(77, hostctl.request(0x21, 9, 0x200, 0, 1), b'\5')
    assert b.gadget.leds == 5
    try:
        await b.computer.control(77, hostctl.request(0x80, 6, 0x600, 0, 10))
        raise AssertionError('the device refuses this descriptor')
    except hostctl.UsbError as e:
        assert str(e) == 'stall'
    b.gadget.type_text('k7')
    assert [await b.poll(77, 5) for _ in range(4)] == device.key_reports('k7')
    assert not b.held()


@cocotb.test()
async def chip_usb_break_holds_a_key(dut):
    """The report waits for more than the 3 ms after which a device falls
    asleep. Other requests pass meanwhile, and the computer gets the edit."""
    b = await bench(dut)
    b.gadget.type_text('2')
    await b.arm(*usbbreak.breakpoint(b.down, 1, 2, 0x1F))
    assert await b.poll(9, 4) is None and b.held()
    assert await b.report() == device.key_reports('2')[0]
    begin, naks = now(), 0
    b.longest_quiet = 0
    while now() - begin < 3_600_000_000:
        assert await b.computer.interrupt_in(9, 1) is None
        naks += 1
        await Timer(700, 'us')
    await b.computer.control(9, hostctl.request(0x21, 9, 0x200, 0, 1), b'\2')
    assert b.gadget.leds == 2 and b.held()
    await b.spi.write(usbbreak.BYTES + 2, [0x26])
    await b.release()
    assert await b.poll(9, 1) == device.key_reports('9')[0]
    assert await b.poll(9, 4) == bytes(8)
    assert naks >= 4 and b.longest_quiet < 1_500_000_000, b.longest_quiet
    sent, got = data_of(b.sigrok(b.dev)), data_of(b.sigrok(b.pc))
    assert device.key_reports('2')[0] in sent and device.key_reports('9')[0] not in sent
    assert device.key_reports('9')[0] in got and device.key_reports('2')[0] not in got


class MediaKeys(device.Keyboard):
    """A keyboard whose media keys have a report endpoint of their own, 2."""

    def reset(self):
        super().reset()
        self.media, self.media_toggle = [], 0

    def _in(self, endp):
        if endp != 2 or not self.configuration:
            return super()._in(endp)
        if not self.media:
            return link.handshake(link.NAK)
        self.last_in = 'media'
        return link.data_packet(link.DATA1 if self.media_toggle else link.DATA0, self.media[0])

    def _acked(self):
        if self.last_in != 'media':
            return super()._acked()
        self.last_in = None
        self.media.pop(0)
        self.media_toggle ^= 1


async def in_step(dut, order):
    """A computer polls every report endpoint of a device in the same frame, one
    right behind the other. None may wait for ever because another is first."""
    b = await bench(dut, gadget=MediaKeys())
    b.gadget.type_text('a')
    b.gadget.media += [b'\xE9\0', b'\0\0']
    got = {1: [], 2: []}
    for _ in range(10):
        for endp in order:
            report = await b.computer.interrupt_in(9, endp)
            if report is not None:
                got[endp].append(report)
        await Timer(round(120 * BIT), 'ps')     # a frame is longer, to no effect
    assert got == {1: device.key_reports('a'), 2: [b'\xE9\0', b'\0\0']}, got


@cocotb.test()
async def chip_usb_break_endpoint_2_last(dut):
    await in_step(dut, (1, 2))


@cocotb.test()
async def chip_usb_break_endpoint_1_last(dut):
    await in_step(dut, (2, 1))


async def uneven(dut, often, seldom):
    """A mouse and a keyboard in one device: `often` always has a report, and the
    computer asks for it twice as often and first. The other one must get its turn."""
    b = await bench(dut, gadget=MediaKeys())
    count = 12
    if often == 2:
        b.gadget.media += [bytes([n, 0]) for n in range(1, count + 1)]
        b.gadget.type_text('a')
        want = device.key_reports('a')
    else:
        b.gadget.reports += [bytes([n]) + bytes(7) for n in range(1, count + 1)]
        want = [b'\xE9\0', b'\0\0']
        b.gadget.media += want
    got = {1: [], 2: []}
    for frame in range(count):
        for endp in (often, seldom) if frame % 2 == 0 else (often,):
            report = await b.computer.interrupt_in(9, endp)
            if report is not None:
                got[endp].append(report)
        await Timer(round(120 * BIT), 'ps')
    assert got[seldom] == want, got
    assert [r[0] for r in got[often]] == list(range(1, len(got[often]) + 1)) and len(got[often]) > 2, got


@cocotb.test()
async def chip_usb_break_endpoint_1_seldom(dut):
    await uneven(dut, 2, 1)


@cocotb.test()
async def chip_usb_break_endpoint_2_seldom(dut):
    await uneven(dut, 1, 2)


@cocotb.test()
async def chip_usb_break_short_report(dut):
    """Bytes that a report does not have read as 0, not as its CRC or as what
    was there before."""
    b = await bench(dut)
    long = bytes(range(0xA1, 0xA9))
    crc = link.data_packet(link.DATA1, b'\x31\x32\x33')[-2:]
    b.gadget.reports += [long, b'\x31\x32\x33']
    await b.arm(*usbbreak.breakpoint(b.down, 0, 3, crc[0]))
    await b.arm(*usbbreak.breakpoint(b.down, 1, 7, long[7], 0xFE))
    assert await b.poll(9, 4) is None and b.held()          # the long one, by byte 7
    await b.arm(*usbbreak.breakpoint(b.down, 1, 6, long[6]))
    await b.release()
    assert await b.poll(9, 1) == long
    assert await b.poll(9, 4) == b'\x31\x32\x33'
    await b.arm(*usbbreak.breakpoint(b.down, 3, 5, 0))
    b.gadget.reports += [b'\x31\x32\x33']
    assert await b.poll(9, 4) is None and b.held()          # byte 5 is not there
    assert await b.report() == b'\x31\x32\x33'
    await b.release()
    assert await b.poll(9, 1) == b'\x31\x32\x33'


@cocotb.test()
async def chip_usb_break_lost_packets(dut):
    """The device misses packets and sends damaged ones. Nothing is lost and
    nothing comes twice."""
    b = await bench(dut)
    missed = []

    def once(kind, count=1):
        left = [count]

        def check(packet):
            if left[0] and packet[0] == kind:
                left[0] -= 1
                missed.append(link.PID_NAMES[kind])
                return True
            return False
        return check

    # The ACK to a SETUP gets lost while the computer already sends data.
    turn = [1]

    def spoil(reply):
        if reply[0] == link.ACK and turn[0]:
            turn[0] -= 1
            missed.append('spoilt ACK')
            return 12
    b.spoil_reply = spoil
    await b.computer.control(9, hostctl.request(0x21, 9, 0x200, 0, 1), b'\7')
    assert b.gadget.leds == 7 and missed == ['spoilt ACK']
    b.spoil_reply = lambda reply: None
    for kind in (link.SETUP, link.OUT, link.IN, link.DATA0):
        b.deaf = once(kind)
        value = 0x10 + len(missed)
        await b.computer.control(9, hostctl.request(0x21, 9, 0x200, 0, 1), bytes([value]))
        assert b.gadget.leds == value
    b.deaf = once(link.IN)
    assert await b.computer.get_descriptor(9, 1, 0, 18) == device.DEVICE_DESCRIPTOR
    # The ACK to a report gets lost, so it comes twice, and stops twice.
    b.deaf = once(link.ACK)
    await b.arm(*usbbreak.every_report(b.down, 0))
    b.gadget.type_text('a')
    got, stops = [], 0
    for _ in range(12):
        report = await b.poll(9, 1)
        if report is not None:
            got.append(report)
        if b.held():
            stops += 1
            await b.release()
    assert got == device.key_reports('a') and stops == 3
    assert missed[1:] == ['SETUP', 'OUT', 'IN', 'DATA0', 'IN', 'ACK']


@cocotb.test()
async def chip_usb_break_damaged_report(dut):
    """FV-58. One bit of a report arrives turned, in SYNC, in the packet ID or in
    the data, while the computer already waits for a descriptor. The chip lets
    the packet end before it sends (`Port.see` stops the test if both ends
    drive), asks again, and both answers come once."""
    b = await bench(dut)
    for bit in (6, 15, 40):
        report = bytes([0, 0, bit, 0xFF, 0xFF, 0, 0, 1])
        await b.send(link.token(link.SETUP, 9, 0))
        await b.send(link.data_packet(link.DATA0, hostctl.request(0x80, 6, 0x100, 0, 8)))
        assert await b.receive() == [link.ACK]
        await Timer(round(400 * BIT), 'ps')     # the device has the request
        turn = [bit]
        b.spoil_reply = lambda reply: turn.pop() if turn and len(reply) == 11 else None
        b.gadget.reports.append(report)
        got = {1: [], 0: []}
        for _ in range(8):
            for endp in (1, 0):
                if got[endp]:
                    continue
                await b.send(link.token(link.IN, 9, endp))
                answer = await b.receive()
                if answer and answer[0] in link.DATA:
                    got[endp].append(bytes(link.payload(answer)))
                    await b.send(link.handshake(link.ACK))
        assert got == {1: [report], 0: [device.DEVICE_DESCRIPTOR[:8]]} and not turn, (bit, got)


@cocotb.test()
async def chip_usb_break_reset_while_held(dut):
    """The computer resets the bus at a stop. The report is gone, as it would
    be on a cable, and the device is found again."""
    b = await bench(dut)
    await b.arm(*usbbreak.every_report(b.down, 3))
    b.gadget.type_text('x')
    assert await b.poll(9, 4) is None and b.held()
    b.gadget.reports.clear()
    b.computer.toggles = {}
    info = await b.computer.enumerate(new_address=4)
    assert info['device'] == device.DEVICE_DESCRIPTOR
    await b.computer.control(4, hostctl.request(0, 9, 1, 0, 0))
    await b.arm(*usbbreak.empty(b.down, 3))
    b.gadget.type_text('y')
    assert [await b.poll(4, 5) for _ in range(2)] == device.key_reports('y')


@cocotb.test()
async def chip_usb_break_random(dut):
    """Random reports, breakpoints and edits. demos/usb-break/faults.py is the
    long version, with damaged packets, on a faster simulator."""
    rand = random.Random(int(os.environ.get('BLIND_SEED', '1')))
    b = await bench(dut)
    stops = 0
    for _ in range(8):
        rules = [(rand.randrange(8), rand.randrange(4), 3) for _ in range(rand.randrange(3))]
        for slot in range(usbbreak.SLOTS):
            await b.arm(*(usbbreak.breakpoint(b.down, slot, *rules[slot]) if slot < len(rules)
                          else usbbreak.empty(b.down, slot)))
        report = bytes(rand.randrange(256) for _ in range(rand.randint(1, 8)))
        b.gadget.reports.append(report)
        full = report.ljust(8, b'\0')
        if any(full[k] & mask == value for k, value, mask in rules):
            stops += 1
            assert await b.poll(9, 4) is None and b.held()
            assert await b.report() == report
            k, value = rand.randrange(len(report)), rand.randrange(256)
            await b.spi.write(usbbreak.BYTES + k, [value])
            report = report[:k] + bytes([value]) + report[k + 1:]
            await b.release()
        assert await b.poll(9, 5) == report
        assert not b.held()
    dut._log.info('%d stops', stops)
    assert 1 < stops < 8
