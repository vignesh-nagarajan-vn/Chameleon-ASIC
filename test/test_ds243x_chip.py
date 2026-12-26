"""The DS2432 1-Wire EEPROM through the chip pins (public draw #36): write and
read the scratchpad, read the memory. The chip is the controller for a model
of the device."""

import cocotb

from test import reset  # noqa: F401
from draw_bench import rng, stack, texts, refused
from draw_links import onewire_device, talk, listen, crc16, DQ
from draw_onewire import network, rom_code, value, wire, CHANNELS, RATE

SIGROK_ID = 'ds243x'
PROGRAM = 'onewire_link/onewire_controller.cham'     # network() of draw_onewire loads it
FAMILY = 0x33


def check(samples, want):
    # A presence pulse says nothing new.
    ann = stack([('onewire_link', {}), ('onewire_network', {}), (SIGROK_ID, {})], samples, RATE,
                CHANNELS)
    got = [t for t in texts(ann) if t != 'Reset/presence: true']
    assert got == want, (got, want)


def both(word):
    """A CRC16 on the wire: inverted, low byte first."""
    return [~word & 0xFF, ~word >> 8 & 0xFF]


def hexes(data):
    return ','.join('0x%02x' % v for v in data)


def said(rom, *lines):
    return ['ROM: 0x%016x (family code is 0x33, DS2432 detected)' % value(rom), *lines]


async def start(dut, name):
    """The link and a DS2432 with a ROM code, a memory and a scratchpad."""
    b, link = await wire(dut)
    r = rng(name)
    rom, memory = rom_code(FAMILY, r), [r.randrange(256) for _ in range(128)]
    state = {'address': [8 * r.randrange(16), 0], 'pad': [r.randrange(256) for _ in range(8)],
             'status': 0x5F}                       # ends at offset 7

    def function():
        command, = yield from listen(1)
        if command == 0x0F:
            state['address'] = yield from listen(2)
            state['pad'] = yield from listen(8)
            yield from talk(both(crc16([0x0F] + state['address'] + state['pad'])))
        elif command == 0xAA:
            data = state['address'] + [state['status']] + state['pad']
            yield from talk(data + both(crc16([0xAA] + data)))
        elif command == 0xF0:
            low, high = yield from listen(2)
            yield from talk(memory[(low | high << 8):])
    cocotb.start_soon(onewire_device(b, network(rom, function), DQ))
    return b, link, r, rom, memory, state


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_ds243x_write(dut):
    b, link, r, rom, memory, state = await start(dut, 'write')
    address, data = 8 * r.randrange(16), [r.randrange(256) for _ in range(8)]
    got = (await link.run(['reset', ('write', [0x55] + rom + [0x0F, address, 0] + data),
                           ('read', 2)]))[2]
    assert crc16([0x0F, address, 0] + data + got) == 0xB001, got
    assert state['pad'] == data and state['address'] == [address, 0]
    read = (await link.run(['reset', ('write', [0x55] + rom + [0xF0, address, 0]),
                            ('read', 2)]))[2]
    assert read == memory[address:address + 2]
    where = 'Target address: 0x%04x' % address
    check(b.samples((DQ,), RATE), said(
        rom, 'Function command: Write scratchpad (0x0f)', where, 'Data: ' + hexes(data),
        'CRC: ok') + said(
        rom, 'Function command: Read memory (0xf0)', where, *('Data: 0x%02x' % v for v in read)))


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_ds243x_read_and_negative(dut):
    b, link, r, rom, memory, state = await start(dut, 'read')
    got = (await link.run(['reset', ('write', [0x55] + rom + [0xAA]), ('read', 13)]))[2]
    assert got[:11] == state['address'] + [0x5F] + state['pad']
    assert crc16([0xAA] + got) == 0xB001
    want = said(rom, 'Function command: Read scratchpad (0xaa)', 'Target address: 0x%04x' % got[0],
                'Data status (E/S): 0x5f', 'Data: ' + hexes(got[3:11]), 'CRC: ok')
    samples = b.samples((DQ,), RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['CRC: error']))
    fall = [t for t, v in b.edges(DQ) if not v][2 + 80 + 24 + 12]
    dut._log.info(refused(check, b.samples((DQ,), RATE, flip=[(DQ, fall + 8, fall + 50)]), want))
