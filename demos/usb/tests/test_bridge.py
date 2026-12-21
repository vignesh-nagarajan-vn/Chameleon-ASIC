"""usbredir requests should hit the wire. A serial marker gates typing."""

import asyncio

from usbsim import device, hostctl, link, usbredir
from usbsim.bridge import GuestClock, Typist


class Writer:
    def write(self, packet):
        self.last = packet[usbredir.HEADER.size:]

    async def drain(self):
        pass


def test_forward_transfers():
    async def run():
        kb = device.Keyboard()
        bus = hostctl.ModelBus(kb)
        writer = Writer()
        bridge = usbredir.Bridge(hostctl.Host(bus), None, writer)
        await bridge.attach()
        assert kb.address == 1
        assert not any('value 03' in entry for entry in kb.log)
        bus.trace.clear()
        # A repeated device descriptor read must go to the device.
        cmd = usbredir.CONTROL.pack(128, 6, 128, 0, 0x100, 0, 8)
        await bridge.handle(usbredir.CONTROL_PACKET, 1, cmd)
        assert writer.last[usbredir.CONTROL.size:] == device.DEVICE_DESCRIPTOR[:8]
        assert [p[0] for who, p in bus.trace if who == 'host'] == [
            link.SETUP, link.DATA0, link.IN, link.ACK, link.OUT, link.DATA1]
        await bridge.handle(usbredir.SET_CONFIGURATION, 2, bytes([1]))
        assert kb.configuration == 1
        kb.configuration = 0
        await bridge.handle(usbredir.GET_CONFIGURATION, 3, b'')
        assert writer.last == bytes([usbredir.SUCCESS, 0])
        bus.trace.clear()
        await bridge.handle(usbredir.GET_ALT_SETTING, 4, bytes([0]))
        assert bus.trace[0][1][0] == link.SETUP
        assert writer.last == bytes([usbredir.SUCCESS, 0, 0])
        bus.trace.clear()
        await bridge.handle(usbredir.INTERRUPT_PACKET, 5, usbredir.INTERRUPT.pack(2, 0, 1) + b'x')
        assert bus.trace[0][1] == list(link.token(link.OUT, 1, 2))

    asyncio.run(run())


def test_wait_for_guest_and_ack(tmp_path):
    reports = []

    async def enqueue(report):
        reports.append(report)

    async def run():
        serial = tmp_path / 'guest.log'
        serial.write_bytes(b'H1: waiting')
        typist = Typist('a', serial, enqueue)
        await typist.poll(None)
        assert not reports
        serial.write_bytes(b'H1: ready\r\n')
        await typist.poll(None)
        await typist.poll(None)
        assert reports == device.key_reports('a')[:1]
        await typist.poll(reports[0])
        assert reports == device.key_reports('a')

    asyncio.run(run())



def test_guest_clock_resumes_after_transfer_error(monkeypatch):
    calls = []
    clock = GuestClock.__new__(GuestClock)
    clock.lock = asyncio.Lock()
    monkeypatch.setattr(clock, 'command', calls.append)

    async def run():
        try:
            async with clock:
                raise hostctl.UsbError('stall')
        except hostctl.UsbError:
            pass
        assert not clock.lock.locked()
        assert calls == ['stop', 'cont']

    asyncio.run(run())
