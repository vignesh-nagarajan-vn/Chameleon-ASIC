"""The chip as a USB device: the host enumerates it through its pins.

The chip runs demos/usb/firmware/usb_dev.cham on today's chip (ISA v1.3)
and an MCU on SPI (mcu.py) stages its replies. The host is
usbsim.hostctl, the same controller the packet-level tests use, on one
shared D+/D- pair (pins.SharedPair). Every packet on the wire is encoded
and decoded by usbsim.link, which shares no code with the chip.
"""

import json
import os

import cocotb
import cocotb.utils
from cocotb.triggers import ClockCycles

from test import reset
from usbsim import device, hostctl, link
from pins import BIT, PinBus, SharedPair
from mcu import Mcu
import sigrok_wire


async def start(dut, text=''):
    spi = await reset(dut)
    pair = SharedPair(dut)
    bus = PinBus(dut, pair)
    kb = device.Keyboard(text)
    mcu = Mcu(dut, spi, kb)
    await mcu.load()
    cocotb.start_soon(mcu.run())
    await ClockCycles(dut.clk, 8 * BIT)
    return pair, bus, kb, mcu


def dump(dut, bus, mcu, last=40):
    for t, who, what in bus.trace[-last:]:
        dut._log.info('%10d ns %-6s %s', t, who, what)
    dut._log.info('MCU events: %s', mcu.events[-last:])


async def until(dut, cond, bits=400):
    """Wait for the MCU: it reads one SPI word in about 20 bit times."""
    for _ in range(bits // 4):
        if cond():
            return True
        await ClockCycles(dut.clk, 4 * BIT)
    return cond()


async def ask_in(bus, ep=0, tries=40):
    """IN to ep until a reply other than NAK, also past timeouts, as
    hostctl does: the chip misses a token while the MCU drains its FIFO."""
    for _ in range(tries):
        await bus.send(link.token(link.IN, 0, ep))
        reply = await bus.receive()
        if reply is not None and reply != link.handshake(link.NAK):
            return reply
    return None


def ms():
    return cocotb.utils.get_sim_time('ns') / 1e6


@cocotb.test()
async def chip_enumerates_as_keyboard(dut):
    """Reset, address, descriptors, configuration, then two key reports
    from the interrupt endpoint: what a host needs to use a keyboard."""
    pair, bus, kb, mcu = await start(dut, 'hi')
    host = hostctl.Host(bus)
    t0 = ms()
    try:
        info = await host.enumerate(new_address=3)
    except hostctl.UsbError:
        dump(dut, bus, mcu)
        raise
    dut._log.info('enumerated in %.1f ms of bus time', ms() - t0)
    assert info['device'] == device.DEVICE_DESCRIPTOR
    assert info['config'] == device.CONFIG_DESCRIPTOR
    assert info['strings'][2] == 'Chameleon HID keyboard'
    assert kb.address == 3
    await host.control(3, hostctl.request(0x00, 9, 1, 0, 0))   # SET_CONFIGURATION 1
    assert kb.configuration == 1
    reports = []
    for _ in range(40):
        r = await host.interrupt_in(3, 1)
        if r is not None:
            reports.append(r)
        if len(reports) == len(device.key_reports('hi')):
            break
    assert reports == device.key_reports('hi'), reports
    if pair.conflicts:
        for t in pair.conflict_at[:3]:
            dut._log.info('conflict at %d ns', t)
            for e in bus.trace:
                if t - 300_000 < e[0] < t + 50_000:
                    dut._log.info('  %10d ns %-6s %s', *e)
    assert pair.conflicts == 0, '%d clocks with host and chip both driving' % pair.conflicts
    # USB 2.0 7.1.18.1: the reply starts within 6.5 bit times of the
    # SE0-to-J edge of the host's EOP. The host releases one bit after it.
    worst = max(pair.turnarounds) / BIT + 1
    dut._log.info('%d replies, turnaround %.2f to %.2f bit times', len(pair.turnarounds),
                  min(pair.turnarounds) / BIT + 1, worst)
    assert worst <= 6.5, worst
    # sigrok reads the whole bus, host and chip packets alike.
    pids, errors = sigrok_wire.decode(pair.edges, pair.clock)
    dut._log.info('sigrok: %d packets on the wire, errors %s', len(pids), errors[:3])
    assert not errors, errors[:3]
    assert pids == sigrok_wire.pid_names(bus.packets), (pids[:20], bus.packets[:20])
    wire = os.environ.get('H1_WIRE')       # for demos/usb/figures
    if wire:
        with open(wire, 'w') as f:
            json.dump({'clock_hz': 60e6, 'bit_clocks': BIT,
                       'edges': [[c, dp, dm] for c, (dp, dm) in pair.edges],
                       'trace': bus.trace, 'end': pair.clock}, f)
    lost = [e for e in mcu.events if e[0] == 'lost']
    dut._log.info('%d MCU events, %d replies lost, %d resets, host log %s',
                  len(mcu.events), len(lost), mcu.resets, host.log)
    dut._log.info('MCU %s', mcu.cost())


@cocotb.test()
async def chip_refuses_bad_crc_and_repeats_a_lost_reply(dut):
    """Must fail twice. A SETUP whose CRC16 is wrong gets no ACK and never
    reaches the device logic. A reply the host does not ACK is sent again,
    with the same data toggle, when the host asks again."""
    pair, bus, kb, mcu = await start(dut)
    setup = hostctl.request(0x80, 6, 0x0100, 0, 8)
    bad = link.data_packet(link.DATA0, setup)
    bad[-1] ^= 0x40
    await bus.send(link.token(link.SETUP, 0, 0))
    await bus.send(bad)
    assert await bus.receive() is None, 'no handshake for a bad CRC16'
    assert await until(dut, lambda: ('no ack', 'SETUP') in mcu.events), mcu.events
    assert kb.log == [], kb.log

    await bus.send(link.token(link.SETUP, 0, 0))
    await bus.send(link.data_packet(link.DATA0, setup))
    assert await bus.receive() == link.handshake(link.ACK)

    first = await ask_in(bus)
    assert first == link.data_packet(link.DATA1, device.DEVICE_DESCRIPTOR[:8]), first
    # No ACK: the host saw a damaged packet. It asks again.
    again = await ask_in(bus)
    assert again == first, again
    assert ('lost', 0) in mcu.events
    await bus.send(link.handshake(link.ACK))
    assert await until(dut, lambda: ('in', 0, link.describe(first)) in mcu.events)
    assert pair.conflicts == 0


@cocotb.test()
async def chip_naks_and_stalls(dut):
    """An IN to endpoint 1 before SET_CONFIGURATION gets NAK; an IN to an
    endpoint the keyboard does not have gets STALL."""
    pair, bus, kb, mcu = await start(dut)
    await bus.send(link.token(link.IN, 0, 1))
    assert await bus.receive() == link.handshake(link.NAK)
    await bus.send(link.token(link.IN, 0, 2))
    assert await bus.receive() == link.handshake(link.STALL)
    assert pair.conflicts == 0
