"""The DS2408 1-Wire switch with 8 channels through the chip pins (public draw
#41). The chip is the controller for a model of the device."""

import cocotb

from test import reset  # noqa: F401
from draw_bench import rng, stack, texts, refused
from draw_links import onewire_device, talk, listen, crc16, DQ
from draw_onewire import network, rom_code, value, wire, CHANNELS, RATE

SIGROK_ID = 'ds2408'
PROGRAM = 'onewire_link/onewire_controller.cham'     # network() of draw_onewire loads it
FAMILY = 0x29


def check(samples, want):
    ann = stack([('onewire_link', {}), ('onewire_network', {}), (SIGROK_ID, {})], samples, RATE,
                CHANNELS)
    # A presence pulse says nothing new.
    got = [t for t in texts(ann) if t != 'Reset/presence: true']
    assert got == want, (got, want)


def said(rom, *lines):
    return ['ROM: 0x%016x (family code 0x29)' % value(rom), *lines]


async def start(dut, name):
    b, link = await wire(dut)
    r = rng(name)
    state = {'latch': 0xFF, 'pressed': r.randrange(256), 'activity': r.randrange(1, 256)}
    rom = rom_code(FAMILY, r)

    def registers():
        """0x88 to 0x8D: logic state, output latch, activity latch, search
        mask, search polarity, control."""
        logic = state['latch'] & ~state['pressed'] & 0xFF
        return [logic, state['latch'], state['activity'], 0, 0, 0x88]

    def function():
        command, = yield from listen(1)
        if command == 0xF0:
            low, high = yield from listen(2)
            data = registers()[low - 0x88:] + [0xFF, 0xFF]
            crc = ~crc16([command, low, high] + data) & 0xFFFF
            yield from talk(data + [crc & 0xFF, crc >> 8])
        elif command == 0x5A:
            new, inverse = yield from listen(2)
            if new ^ inverse == 0xFF:
                state['latch'] = new
                yield from talk([0xAA, registers()[0]])
        elif command == 0xC3:
            state['activity'] = 0
            yield from talk([0xAA] * 4)
    cocotb.start_soon(onewire_device(b, network(rom, function), DQ))
    return b, link, r, rom, state, registers


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_ds2408_write(dut):
    """Set the outputs, then clear the activity latches."""
    b, link, r, rom, state, registers = await start(dut, 'write')
    new = r.randrange(256)
    got = (await link.run(['reset', ('write', [0x55] + rom + [0x5A, new, new ^ 0xFF]),
                           ('read', 2)]))[2]
    assert got == [0xAA, new & ~state['pressed'] & 0xFF] and state['latch'] == new
    done = (await link.run(['reset', ('write', [0x55] + rom + [0xC3]), ('read', 2)]))[2]
    assert done == [0xAA] * 2 and state['activity'] == 0
    # The decoder shows the byte after the confirmation only if it is AA or FF.
    more = {0xAA: ['Success'], 0xFF: ['Fail New State']}.get(got[1], [])
    check(b.samples((DQ,), RATE), said(
        rom, 'Channel Access Write (0x5a)',
        'Data: 0x%02x (bit-inversion correct: 0x%02x)' % (new, new ^ 0xFF), 'Success', *more)
        + said(rom, 'Reset Activity Latches (0xc3)', 'Success'))


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_ds2408_read_and_negative(dut):
    """All registers with their CRC. Then the negative controls."""
    b, link, r, rom, state, registers = await start(dut, 'read')
    got = (await link.run(['reset', ('write', [0x55] + rom + [0xF0, 0x88, 0]), ('read', 10)]))[2]
    assert got[:8] == registers() + [0xFF, 0xFF] and crc16([0xF0, 0x88, 0] + got) == 0xB001
    want = said(rom, 'Read PIO Registers (0xf0)', 'Target address: 0x0088',
                *('Data: 0x%02x' % v for v in got))
    samples = b.samples((DQ,), RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['Data: 0x%02x' % (got[-1] ^ 1)]))
    fall = [t for t, v in b.edges(DQ) if not v][2 + 80 + 16 + 12]
    dut._log.info(refused(check, b.samples((DQ,), RATE, flip=[(DQ, fall + 8, fall + 50)]), want))
