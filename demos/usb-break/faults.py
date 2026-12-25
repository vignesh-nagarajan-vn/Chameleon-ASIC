"""Random traffic through programs/usb_break, with damaged and lost packets.

    python3 demos/usb-break/faults.py HARNESS [SEED ...]

A device with two report endpoints and a computer talk through the chip while
breakpoints come and go. Packets are damaged at random in all four directions,
and each seed also runs without damage and with spikes on the lines.
The run knows what every report must look like at the other end: what the
device sent, with the edits of the breakpoints that match it. Control
transfers with random data run in between, also while a report is held.
"""

import asyncio
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'demos', 'usb')]

from cable import Cable, symbols                    # noqa: E402
from chameleon import asm, usbbreak                 # noqa: E402
from usbsim import device, hostctl, link            # noqa: E402

ADDRESS = 0x55
LONG = bytes(range(200, 255)) * 3                   # a descriptor of many packets


class Gadget(device.Keyboard):
    """Reports of 0 to 8 bytes on endpoints 1 and 2, memory over control
    transfers, and a busy signal now and then."""

    def __init__(self, rand):
        self.rand = rand
        self.queues = {1: [], 2: []}
        super().__init__()

    def reset(self):
        super().reset()
        self.toggle, self.sending = {1: 0, 2: 0}, None
        self.memory, self.wanted = b'', None

    def _in(self, endp):
        if self.rand.random() < .1:
            return link.handshake(link.NAK)
        if endp not in self.queues or not self.configuration:
            return super()._in(endp)
        if not self.queues[endp]:
            return link.handshake(link.NAK)
        self.last_in = self.sending = endp
        return link.data_packet(link.DATA1 if self.toggle[endp] else link.DATA0,
                                self.queues[endp][0])

    def _acked(self):
        if self.last_in in self.queues:
            endp, self.last_in = self.last_in, None
            self.queues[endp].pop(0)
            self.toggle[endp] ^= 1
        else:
            super()._acked()

    def _data(self, expect, pid, data):
        if expect[0] == link.OUT and self.rand.random() < .1:
            return link.handshake(link.NAK)
        return super()._data(expect, pid, data)

    def _setup(self, setup):
        self.ep0_out_toggle = 1
        super()._setup(setup)

    def _request(self, rtype, req, value, index, length):
        if rtype == 0x40 and req == 1:              # write up to 8 bytes
            self.ep0_out_request, self.wanted = 'memory', length
            return b''
        if rtype == 0xC0 and req == 1:
            return self.memory
        if rtype == 0xC0 and req == 2:
            return LONG
        return super()._request(rtype, req, value, index, length)

    def _out_data(self, data):
        if self.ep0_out_request == 'memory':
            self.memory = data
        super()._out_data(data)


class Wire(Cable):
    """Damages a packet now and then: `rate` for each of the four ways."""

    def __init__(self, gadget, rand, rate, harness):
        super().__init__(gadget, harness)
        self.rand, self.rate, self.damaged = rand, rate, 0

    def damage(self, line):
        """Turn one bit time of the packet around."""
        if self.rand.random() >= self.rate or len(line) < 12:
            return line
        self.damaged += 1
        at = self.rand.randrange(len(line) - 3)          # SYNC and packet ID too
        return line[:at] + ('1' if line[at] == '2' else '2') + line[at + 1:]

    def _device(self, raw):
        if self.rand.random() < self.rate:          # the device hears noise
            self.damaged += 1
            self.device.receive([0xC3 ^ 1])
            return '-'
        reply = super()._device(raw)
        return self.damage(reply)

    async def send(self, packet):
        self.trace.append((self.clock, 'computer', link.describe(packet)))
        self.call('t', self.damage(symbols(packet)))

    async def receive(self, timeout_bits=18):
        packet = await super().receive(timeout_bits)
        if packet and self.rand.random() < self.rate:
            self.damaged += 1
            self.last_error = 'noise at the computer'
            return None
        return packet


async def run(seed, harness, reports=40, rate=.03, spikes=None):
    rand = random.Random(seed)
    gadget = Gadget(rand)
    wire = Wire(gadget, rand, rate, harness)
    programs = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_break', 'usb_break.cham'))
    down = next(p for p in programs if p.name == 'usb_break_down')
    stops = repeats = edits = transfers = 0
    try:
        for address, words in usbbreak.setup(programs):
            wire.poke(address, words)
        if spikes:
            wire.call('n', '%d,%g,%d' % (*spikes, seed))
        wire.longest_quiet()
        computer = hostctl.Host(wire, nak_limit=400, retries=60)

        async def control(setup, data=b''):
            # Damaged packets are repeated below this level, so none may fail.
            return await computer.control(ADDRESS, setup, data)

        for _ in range(8):
            try:
                await wire.reset()
                await computer.control(0, hostctl.request(0, 5, ADDRESS, 0, 0))
                assert await computer.get_descriptor(ADDRESS, 1, 0, 18) == device.DEVICE_DESCRIPTOR
                break
            except hostctl.UsbError:
                pass
        await control(hostctl.request(0, 9, 1, 0, 0))
        computer.toggles = {}
        expected, got = {1: [], 2: []}, {1: [], 2: []}
        slots = {}
        count = 0

        def matches(report):
            report = report.ljust(8, b'\0')
            return any(report[k] & mask == value for k, value, mask in slots.values())

        async def something_else():
            nonlocal transfers
            transfers += 1
            kind = rand.randrange(4)
            if kind == 0:
                data = bytes(rand.randrange(256) for _ in range(rand.randint(1, 8)))
                await control(hostctl.request(0x40, 1, 0, 0, len(data)), data)
                assert gadget.memory == data
                assert await control(hostctl.request(0xC0, 1, 0, 0, 64)) == data
            elif kind == 1:
                size = rand.choice((0, 1, 7, 8, 9, 64, 200))
                assert await control(hostctl.request(0xC0, 2, 0, 0, size)) == LONG[:size]
            elif kind == 2:
                try:
                    await computer.control(ADDRESS, hostctl.request(0xC0, 99, 0, 0, 8))
                    raise AssertionError('no stall')
                except hostctl.UsbError:
                    pass
            else:
                assert await control(hostctl.request(0x80, 6, 0x200, 0, 255)) == device.CONFIG_DESCRIPTOR

        while count < reports or any(gadget.queues.values()) or len(got[1]) + len(got[2]) < count:
            # New breakpoints only while nothing is on its way.
            if len(got[1]) + len(got[2]) == count and count < reports:
                if rand.random() < .4:
                    slot = rand.randrange(usbbreak.SLOTS)
                    if slots.pop(slot, None) is None:
                        rule = (rand.randrange(8), rand.randrange(4), 3)
                        slots[slot] = rule
                        words = usbbreak.breakpoint(down, slot, *rule)
                    else:
                        words = usbbreak.empty(down, slot)
                    for address, part in usbbreak.writes(*words):
                        wire.poke(address, part)
                for endp in rand.sample((1, 2), rand.randint(1, 2)):
                    report = bytes(rand.randrange(256) for _ in range(rand.randint(0, 8)))
                    gadget.queues[endp].append(report)
                    expected[endp].append(report)
                    count += 1
            for endp in (1, 2):
                report = await computer.interrupt_in(ADDRESS, endp)
                if report is not None:
                    got[endp].append(report)
            wire.idle(rand.randrange(200, 6000))
            if wire.stopped():
                pid, size = wire.peek(usbbreak.REPORT, 2)
                endp = wire.peek(usbbreak.ENDPOINT)[0]
                if pid >> 8 != (link.DATA1 if computer.toggles.get((ADDRESS, endp)) else link.DATA0):
                    # The device missed an ACK and repeats a report. It stops
                    # again, and the computer will drop it.
                    repeats += 1
                    for address, words in usbbreak.release():
                        wire.poke(address, words)
                    continue
                stops += 1
                report = bytes(v & 0xFF for v in wire.peek(usbbreak.BYTES, 8))[:size]
                assert expected[endp][len(got[endp]):][:1] == [report], (report, endp)
                assert matches(report), report
                for _ in range(rand.randrange(4)):
                    assert await computer.interrupt_in(ADDRESS, endp) is None
                    if rand.random() < .5:
                        await something_else()
                    wire.idle(rand.randrange(60000))
                if size and rand.random() < .7:
                    k, value = rand.randrange(size), rand.randrange(256)
                    wire.poke(usbbreak.BYTES + k, [value])
                    report = report[:k] + bytes([value]) + report[k + 1:]
                    edits += 1
                expected[endp][len(got[endp])] = report
                for address, words in usbbreak.release():
                    wire.poke(address, words)
            elif rand.random() < .15:
                await something_else()
        assert got == expected
        quiet = wire.longest_quiet()
        assert quiet < 3, 'the device was left alone for %.2f ms' % quiet
        return 'seed %d: %d reports, %d stops, %d on repeats, %d edits, %d control transfers, %d packets damaged, ' \
            'quiet %.2f ms' % (seed, count, stops, repeats, edits, transfers, wire.damaged, quiet)
    except BaseException:
        for entry in wire.trace[-30:]:
            print(*entry)
        raise
    finally:
        try:
            wire.close()
        except BrokenPipeError:
            pass


async def stopped_endpoint(harness):
    """The computer asks endpoint 2 once and never again. Its report must not
    stand in the way of endpoint 1 (FV-57), and must still be there later."""
    rand = random.Random(1)
    gadget = Gadget(rand)
    rand.random = lambda: 1.0                       # never busy
    wire = Cable(gadget, harness)
    try:
        for address, words in usbbreak.setup(asm.assemble_file(
                os.path.join(ROOT, 'programs', 'usb_break', 'usb_break.cham'))):
            wire.poke(address, words)
        computer = hostctl.Host(wire, nak_limit=100, retries=5)
        await wire.reset()
        await computer.control(0, hostctl.request(0, 5, ADDRESS, 0, 0))
        await computer.control(ADDRESS, hostctl.request(0, 9, 1, 0, 0))
        gadget.queues[2] += [b'one', b'two']
        assert await computer.interrupt_in(ADDRESS, 2) is None
        wire.idle(60000)
        want = [bytes([k] * 8) for k in range(5)]
        gadget.queues[1] += want
        got = []
        for _ in range(20):
            got.append(await computer.interrupt_in(ADDRESS, 1))
            wire.idle(6000)
        assert [r for r in got if r is not None] == want, got
        late = []
        for _ in range(6):
            late.append(await computer.interrupt_in(ADDRESS, 2))
            wire.idle(6000)
        assert [r for r in late if r is not None] == [b'one', b'two'], late
        return 'an endpoint that the computer forgets: %d reports of the other one pass' % len(want)
    finally:
        wire.close()


if __name__ == '__main__':
    print(asyncio.run(stopped_endpoint(sys.argv[1])), flush=True)
    for number in map(int, sys.argv[2:] or ['1']):
        print(asyncio.run(run(number, sys.argv[1])), flush=True)
        # And with no damage. It shakes the timing, and that can hide a wait
        # that never ends (FV-55).
        print(asyncio.run(run(number, sys.argv[1], reports=12, rate=0)), flush=True)
        # And with a spike of 50 ns every 67 us on each line, at the chip.
        print('spikes,', asyncio.run(run(number, sys.argv[1], reports=12, rate=0, spikes=(3, 4000))),
              flush=True)
