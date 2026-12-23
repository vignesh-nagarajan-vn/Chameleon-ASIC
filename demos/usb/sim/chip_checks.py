"""Run identical wire checks on the Verilator and cocotb pin buses."""

from usbsim import device, hostctl, link
from sim.usb_init import load, send_key


async def enumerate_keyboard(bus, spi):
    host = hostctl.Host(bus, nak_limit=20)
    info = await host.enumerate(new_address=3)
    assert info['device'] == device.DEVICE_DESCRIPTOR
    assert info['config'] == device.CONFIG_DESCRIPTOR
    assert info['strings'] == device.STRINGS
    await host.control(3, hostctl.request(0, 9, 1, 0, 0))
    await host.control(3, hostctl.request(0x21, 10, 0, 0, 0))
    assert await host.get_descriptor(3, 0x22, 0, 255, 0x81) == device.REPORT_DESCRIPTOR
    for report in device.key_reports('hi'):
        await send_key(spi, report)
        for _ in range(10):
            result = await host.interrupt_in(3, 1)
            if result is not None:
                break
        assert result == report, (result, report)


async def crc_and_retry(bus, spi):
    setup = hostctl.request(0x80, 6, 0x0100, 0, 8)
    for byte in (1, 2):
        token = link.token(link.SETUP, 0, 0)
        data = link.data_packet(link.DATA0, setup)
        if byte == 1:
            token[-1] ^= 0x40
        else:
            data[-1] ^= 0x40
        await bus.send(token)
        await bus.send(data)
        assert await bus.receive() is None, 'ACK to damaged SETUP'

    await hostctl.Host(bus).setup(0, setup)
    expected = link.data_packet(link.DATA1, device.DEVICE_DESCRIPTOR[:8])
    # Withhold the first ACK. Data and toggle must both repeat.
    for _ in range(2):
        for attempt in range(10):
            await bus.send(link.token(link.IN, 0, 0))
            reply = await bus.receive()
            if reply != [link.NAK]:
                break
        assert reply == expected, reply
    await bus.send([link.ACK])


async def addressing(bus, spi):
    host = hostctl.Host(bus)
    await bus.send(link.token(link.IN, 0, 1))
    assert await bus.receive() == [link.STALL]      # not configured yet
    await host.control(0, hostctl.request(0, 5, 93, 0, 0))
    for addr in (0, 92, 29):
        await bus.send(link.token(link.IN, addr, 1))
        assert await bus.receive() is None, addr
    bad = link.token(link.IN, 93, 1)
    bad[-1] ^= 8
    await bus.send(bad)
    assert await bus.receive() is None
    await host.control(93, hostctl.request(0, 9, 1, 0, 0))
    await bus.send(link.token(link.IN, 93, 1))
    assert await bus.receive() == [link.NAK]
    for ep in (2, 15):
        await bus.send(link.token(link.IN, 93, ep))
        assert await bus.receive() in ([link.STALL], [link.NAK])
        assert await host.data_out(93, ep, b'x', 0) in ('STALL', 'NAK')
    await bus.reset()
    await bus.send(link.token(link.IN, 93, 1))
    assert await bus.receive() is None
    await bus.send(link.token(link.IN, 0, 1))
    assert await bus.receive() == [link.STALL]


async def main():
    from sim.fast import FastBus
    for check in (addressing, crc_and_retry, enumerate_keyboard):
        bus = FastBus()
        try:
            await load(bus)
            bus.idle(320)
            await check(bus, bus)
            print(check.__name__, 'passed')
        finally:
            bus.close()


if __name__ == '__main__':
    import asyncio
    asyncio.run(main())
