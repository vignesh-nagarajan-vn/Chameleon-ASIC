"""The 1-Wire network layer through the chip pins (public draw #4). The chip
is the controller (onewire_link) and, on a second pad of the same wire, a
device (onewire_device.cham). One device model of the bench shares the wire,
so the search has to tell the two apart."""

import cocotb

from test import reset  # noqa: F401
from draw_bench import rng, stack, texts, refused
from draw_links import onewire_device, talk, crc8, DQ
from draw_onewire import (network, rom_code, search, value, wire, chip_device, together,
                          CHANNELS, RATE)

SIGROK_ID = 'onewire_network'


def check(samples, want):
    ann = stack([('onewire_link', {}), (SIGROK_ID, {})], samples, RATE, CHANNELS)
    assert texts(ann) == want, (texts(ann), want)


def said(command, rom=None, data=()):
    out = ['Reset/presence: true', "ROM command: 0x%02x '%s'" % (command, {
        0xF0: 'Search ROM', 0x55: 'Match ROM', 0xCC: 'Skip ROM', 0x33: 'Read ROM'}[command])]
    if rom:
        out.append('ROM: 0x%016x' % value(rom))
    return out + ['Data: 0x%02x' % v for v in data]


def setup(r):
    roms = [rom_code(0x28, r) for _ in range(2)]
    pads = [[r.randrange(256) for _ in range(8)] for _ in range(2)]
    return roms, [p + [crc8(p)] for p in pads]


def model(rom, pad):
    def function():
        command = 0
        for k in range(8):
            command |= (yield None) << k
        if command == 0xBE:
            yield from talk(pad)
    return network(rom, function)


def order(roms):
    """The order of the search: 0 first at the lowest bit that differs."""
    differ = value(roms[0]) ^ value(roms[1])
    bit = differ & -differ
    return sorted(roms, key=lambda rom: value(rom) & bit), bit.bit_length() - 1


async def one_pass(dut, second):
    b, link = await wire(dut)
    roms, pads = setup(rng('search'))
    cocotb.start_soon(onewire_device(b, together(model(roms[0], pads[0])), DQ))
    await chip_device(b, roms[1], pads[1])
    (low, high), conflict = order(roms)
    if second:
        got = await search(link, low, conflict)
        assert got == (high, -1), got
    else:
        got = await search(link)
        assert got == (low, conflict), got
    check(b.samples((DQ,), RATE), said(0xF0, got[0]))


@cocotb.test(timeout_time=6, timeout_unit='ms')
async def chip_onewire_search(dut):
    """The first pass finds one device and where the two differ."""
    await one_pass(dut, False)


@cocotb.test(timeout_time=6, timeout_unit='ms')
async def chip_onewire_search_on(dut):
    """The second pass takes the other way there and finds the other one."""
    await one_pass(dut, True)


@cocotb.test(timeout_time=6, timeout_unit='ms')
async def chip_onewire_select_and_negative(dut):
    """Match ROM for each device and a read; the other one stays silent.
    Then a ROM code nobody has, and a wrong bit in the recording."""
    b, link = await wire(dut)
    roms, pads = setup(rng('select'))
    cocotb.start_soon(onewire_device(b, model(roms[0], pads[0]), DQ))
    await chip_device(b, roms[1], pads[1])
    want = []
    for rom, pad in zip(roms, pads):
        got = await link.run(['reset', ('write', [0x55] + rom + [0xBE]), ('read', 9)])
        assert got[0] and got[2] == pad, (got, pad)
        want += said(0x55, rom, [0xBE] + pad)
    nobody = list(roms[1])
    nobody[6] ^= 0x10
    got = await link.run(['reset', ('write', [0x55] + nobody + [0xBE]), ('read', 1)])
    assert got[0] and got[2] == [0xFF], got
    want += said(0x55, nobody, [0xBE, 0xFF])
    check(b.samples((DQ,), RATE), want)
    wrong = list(want)
    wrong[2] = 'ROM: 0x%016x' % (value(roms[0]) ^ 1 << 20)
    dut._log.info(refused(check, b.samples((DQ,), RATE), wrong))
    fall = [t for t, v in b.edges(DQ) if not v][2 + 8 + 21]       # a bit of the first ROM code
    seen = refused(check, b.samples((DQ,), RATE, flip=[(DQ, fall + 10, fall + 40)]), want)
    dut._log.info(seen)


@cocotb.test(timeout_time=6, timeout_unit='ms')
async def chip_onewire_alone(dut):
    """The chip's device alone: Read ROM and Skip ROM, and a command for its
    host."""
    b, link = await wire(dut)
    roms, pads = setup(rng('alone'))
    await chip_device(b, roms[1], pads[1])
    got = await link.run(['reset', ('write', [0x33]), ('read', 8)])
    assert got[2] == roms[1]
    got = await link.run(['reset', ('write', [0xCC, 0xBE]), ('read', 9)])
    assert got[2] == pads[1]
    got = await link.run(['reset', ('write', [0xCC, 0x4E, 0x35])])
    assert got[0]
    heard = [int('{:08b}'.format(w)[::-1], 2) for w in await b.get(2, 2)]
    assert heard == [0x4E, 0x35], heard
    check(b.samples((DQ,), RATE), said(0x33, roms[1]) + said(0xCC, None, [0xBE] + pads[1])
          + said(0xCC, None, [0x4E, 0x35]))
