"""The DS28EA00 1-Wire thermometer through the chip pins (public draw #11).
The chip is the controller for a device model with a conversion time, and
both the controller and the thermometer (onewire_device.cham)."""

import cocotb

from test import reset  # noqa: F401
from draw_bench import rng, stack, texts, refused
from draw_links import onewire_device, talk, listen, crc8, DQ
from draw_onewire import network, rom_code, value, wire, chip_device, CHANNELS, RATE

SIGROK_ID = 'ds28ea00'
FAMILY = 0x42
NAMES = {0x44: 'Convert temperature', 0xBE: 'Read scratchpad'}


def scratchpad(celsius, r):
    """Temperature in 1/16 degree, two alarm bytes, configuration (12 bit),
    three reserved bytes, CRC."""
    raw = round(celsius * 16) & 0xFFFF
    data = [raw & 0xFF, raw >> 8, r.randrange(256), r.randrange(256), 0x7F, 0xFF, 0x0C, 0x10]
    return data + [crc8(data)]


def celsius(pad):
    raw = pad[0] | pad[1] << 8
    return (raw - (raw >> 15 << 16)) / 16


def check(samples, want):
    ann = stack([('onewire_link', {}), ('onewire_network', {}), (SIGROK_ID, {})], samples, RATE,
                CHANNELS)
    assert texts(ann) == want, (texts(ann), want)


def said(rom, command, data):
    kind = {0x44: 'Temperature conversion status', 0xBE: 'Scratchpad data'}[command]
    out = ['Reset/presence: true'] + (['ROM: 0x%016x' % value(rom)] if rom else [])
    return out + ["Function command: 0x%02x '%s'" % (command, NAMES[command])] + [
        '%s: 0x%02x' % (kind, v) for v in data]


@cocotb.test(timeout_time=6, timeout_unit='ms')
async def chip_ds28ea00_model(dut):
    """Match ROM and Convert T, read slots until the conversion is over, then
    the scratchpad with a temperature below zero."""
    b, link = await wire(dut)
    r = rng('model')
    rom, busy = rom_code(FAMILY, r), r.randrange(9, 15)
    state = {'pad': scratchpad(85.0, r)}
    temperature = -r.randrange(1, 16 * 40) / 16
    after = scratchpad(temperature, r)

    def function():
        command, = yield from listen(1)
        if command == 0x44:
            for _ in range(busy):              # 0 while it converts
                yield 0
            state['pad'] = after
        elif command == 0xBE:
            yield from talk(state['pad'])
    cocotb.start_soon(onewire_device(b, network(rom, function), DQ))
    got = await link.run(['reset', ('write', [0x55] + rom + [0x44]), ('read', 2)])
    assert got[2] == [0, 0xFF << busy - 8 & 0xFF], got
    pad = (await link.run(['reset', ('write', [0x55] + rom + [0xBE]), ('read', 9)]))[2]
    assert crc8(pad) == 0 and celsius(pad) == temperature, (pad, temperature)
    check(b.samples((DQ,), RATE), said(rom, 0x44, got[2]) + said(rom, 0xBE, pad))


@cocotb.test(timeout_time=6, timeout_unit='ms')
async def chip_ds28ea00_chip_and_negative(dut):
    """The chip is the thermometer too. Then the negative controls."""
    b, link = await wire(dut)
    r = rng('chip')
    rom, temperature = rom_code(FAMILY, r), r.randrange(16 * 100) / 16
    mine = scratchpad(temperature, r)
    await chip_device(b, rom, mine)
    pad = (await link.run(['reset', ('write', [0x55] + rom + [0xBE]), ('read', 9)]))[2]
    assert pad == mine and celsius(pad) == temperature
    want = said(rom, 0xBE, pad)
    samples = b.samples((DQ,), RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['Scratchpad data: 0x%02x' % (pad[8] ^ 1)]))
    fall = [t for t, v in b.edges(DQ) if not v][2 + 72 + 8 + 12]
    dut._log.info(refused(check, b.samples((DQ,), RATE, flip=[(DQ, fall + 8, fall + 50)]), want))
