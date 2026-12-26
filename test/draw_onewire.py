"""The 1-Wire network layer for the public-draw tests: ROM commands of a
device model and the search of a host, from Maxim application notes 126 and
187. Devices are generators for onewire_device in draw_links.py."""

from draw_bench import DrawBench, bidir
from draw_links import OneWireLink, DQ, crc8, listen, talk

from test import reset

CHIP_DQ = bidir(4)            # the chip's own device, on the same wire as DQ
SCALE = 15
CHANNELS = {'owr': 0}
RATE = 2e6                    # samples per second of protocol time


def rom_code(family, r):
    """8 bytes: family, serial number, CRC."""
    code = [family] + [r.randrange(256) for _ in range(6)]
    return code + [crc8(code)]


def value(data):
    return int.from_bytes(bytes(data), 'little')


def network(rom, function=None):
    """A device: ROM commands, then `function()`, a generator."""
    def run():
        command, = yield from listen(1)
        rom_bits = [value(rom) >> k & 1 for k in range(64)]
        if command == 0xF0:
            for bit in rom_bits:
                yield bit
                yield 1 - bit
                if (yield None) != bit:
                    return
        elif command == 0x55:
            for bit in rom_bits:
                if (yield None) != bit:
                    return
        elif command == 0x33:
            yield from talk(rom)
        elif command != 0xCC:
            return
        if function:
            yield from function()
    return run


def together(*protocols):
    """Several devices on one wire: a 0 of any of them wins."""
    def run():
        gens = [p() for p in protocols]
        want = [next(g) for g in gens]
        while gens:
            sent = [w for w in want if w is not None]
            line = yield (min(sent) if sent else None)
            keep = []
            for g, w in zip(gens, want):
                try:
                    keep.append((g, g.send(line if w is None else w)))
                except StopIteration:
                    pass
            gens, want = [k[0] for k in keep], [k[1] for k in keep]
    return run


async def search(link, rom=None, last=-1):
    """One pass of the ROM search of application note 187, lowest bits first.
    `rom` and `last` are the result of the pass before. Returns the ROM code
    and the last bit where it took 0 at a conflict, -1 when all are found."""
    old = [value(rom) >> k & 1 for k in range(64)] if rom else [0] * 64
    way = [old[k] if k < last else int(k == last) for k in range(64)]
    got = await link.run(['reset', ('write', [0xF0])] + [('triplet', w) for w in way])
    assert got[0], 'no presence'
    zero, new = -1, 0
    for k, (bit, complement, direction) in enumerate(got[2:]):
        assert not (bit and complement), 'nobody answered bit %d' % k
        if not bit and not complement and not direction:
            zero = k
        new |= direction << k
    code = list(new.to_bytes(8, 'little'))
    assert crc8(code) == 0
    return code, zero


async def wire(dut):
    """Bench and controller link, with a second pad on the same wire."""
    b = DrawBench(dut, await reset(dut), scale=SCALE, od=(DQ, CHIP_DQ), ties=[(DQ, CHIP_DQ)])
    return b, await OneWireLink(b).open()


async def chip_device(b, rom, scratch, path='onewire_network/onewire_device.cham', engine=2):
    """The chip's own device on CHIP_DQ."""
    prog = await b.load(engine, path, 1.0, base=0x80, outs=(CHIP_DQ,), ins=(CHIP_DQ,),
                        in_right=False)
    pad = list(scratch) + [0xFF] * (12 - len(scratch))
    await b.spi.write(prog.labels['rom'], [value(rom[:4]), value(rom[4:])])
    await b.spi.write(prog.labels['scratch'], [value(pad[k:k + 4]) for k in (0, 4, 8)])
    await b.start(engine)
    return prog
