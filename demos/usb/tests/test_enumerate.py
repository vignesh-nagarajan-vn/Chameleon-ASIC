"""The host controller enumerates the reference keyboard and reads keys."""

import asyncio

import pytest

from usbsim import device, hostctl, link


def run(coro):
    return asyncio.run(coro)


def test_enumeration_reads_every_descriptor():
    kb = device.Keyboard()
    host = hostctl.Host(hostctl.ModelBus(kb))
    info = run(host.enumerate(new_address=5))
    assert kb.address == 5
    assert info['device'] == device.DEVICE_DESCRIPTOR
    assert info['config'] == device.CONFIG_DESCRIPTOR
    assert info['strings'][2] == 'Chameleon HID keyboard'
    interfaces, endpoints = hostctl.parse_config(info['config'])
    assert interfaces == [{'number': 0, 'alt': 0, 'class': 3, 'subclass': 1, 'protocol': 1}]
    assert endpoints[0]['address'] == 0x81 and endpoints[0]['max_packet'] == 8


def test_descriptors_are_well_formed():
    d = device.DEVICE_DESCRIPTOR
    assert len(d) == d[0] == 18
    c = device.CONFIG_DESCRIPTOR
    assert len(c) == (c[2] | c[3] << 8)
    assert device.HID_DESCRIPTOR[1] == 0x21
    assert device.HID_DESCRIPTOR[7] == len(device.REPORT_DESCRIPTOR)


def test_typing_and_leds():
    kb = device.Keyboard('Hi\n')
    host = hostctl.Host(hostctl.ModelBus(kb))

    async def go():
        await host.enumerate()
        with pytest.raises(hostctl.UsbError):
            await host.interrupt_in(1, 1)   # not configured yet: endpoint 1 stalls
        await host.control(1, hostctl.request(0x00, 9, 1, 0, 0))
        await host.control(1, hostctl.request(0x21, 0x0A, 0, 0, 0))   # SET_IDLE
        await host.control(1, hostctl.request(0x21, 0x09, 0x0200, 0, 1), b'\x02')
        reports = []
        while True:
            r = await host.interrupt_in(1, 1)
            if r is None:
                break
            reports.append(r)
        return reports

    reports = run(go())
    assert reports == device.key_reports('Hi\n')
    assert reports[0][0] == device.LEFT_SHIFT and reports[0][2] == 0x0B   # H
    assert kb.leds == 0x02


def test_unknown_request_stalls_then_recovers():
    kb = device.Keyboard()
    host = hostctl.Host(hostctl.ModelBus(kb))

    async def go():
        await host.enumerate()
        with pytest.raises(hostctl.UsbError):
            await host.control(1, hostctl.request(0xC0, 0x55, 0, 0, 4))
        # The next SETUP clears a protocol stall (USB 2.0 8.5.3.4).
        return await host.get_descriptor(1, 1, 0, 18)

    assert run(go()) == device.DEVICE_DESCRIPTOR


def test_lost_ack_does_not_lose_a_key():
    """The host's ACK to a report is lost: the device sends the report again
    with the same toggle, and the host must not count it twice."""
    kb = device.Keyboard('ab')
    bus = hostctl.ModelBus(kb)
    host = hostctl.Host(bus)

    class LossyBus(hostctl.ModelBus):
        drop_next_ack = False

        async def send(self, packet):
            if packet == [link.ACK] and self.drop_next_ack:
                self.drop_next_ack = False
                return
            await super().send(packet)

    async def go():
        await host.enumerate()
        await host.control(1, hostctl.request(0x00, 9, 1, 0, 0))
        lossy = LossyBus(kb)
        host.bus = lossy
        lossy.drop_next_ack = True
        got = []
        for _ in range(10):
            r = await host.interrupt_in(1, 1)
            if r is not None:
                got.append(r)
        return got

    assert run(go()) == device.key_reports('ab')
