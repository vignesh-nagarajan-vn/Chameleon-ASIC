"""The Z80 bus through the chip pins (public draw #56): the chip runs the bus
cycles of a small program against a model of memory and ports."""

import cocotb

from test import reset
from chameleon import oracle
from draw_bench import DrawBench, bidir, out, rng, stack, named, refused

SIGROK_ID = 'z80'
RATE = 15e6
DATA = tuple(bidir(k) for k in range(8))
M1, RD, WR, MREQ, IORQ = CONTROL = tuple(out(k) for k in range(1, 6))
# The two phases of each cycle, from figures 5 to 7 of the user manual: which of M1, RD, WR, MREQ, IORQ are low.
CYCLES = {'fetch': (0b00001, 0b01011), 'memrd': (0, 0b01010), 'memwr': (0b01000, 0b01100),
          'iord': (0, 0b10010), 'iowr': (0, 0b10100)}


def fixed_decoder():
    """The decoder writes `samplenum` in start(). In pysigrok that is read only:
    ignore the write. Nothing else of the decoder changes."""
    cls = oracle.get_decoder(SIGROK_ID)
    if 'samplenum' not in vars(cls):
        number = cls.samplenum
        cls.samplenum = property(number.fget, lambda self, value: None)


def words(kind, byte=0):
    first, second = (31 & ~v for v in CYCLES[kind])
    return first | second << 5, byte | (256 if kind.endswith('wr') else 0)


def asm(value, digits=2):
    """A number as Z80 assemblers want it: a 0 before a letter."""
    text = '%0*X' % (digits, value)
    return ('0' if text[0] > '9' else '') + text + 'h'


def program(r):
    """(cycles, instructions, operands) as the CPU makes them."""
    a, b, n, port, high, low, x = (r.randrange(256) for _ in range(7))
    m = r.randrange(255)
    cycles = [('fetch', 0x01), ('memrd', low), ('memrd', high),            # LD BC,nn
              ('fetch', 0x3A), ('memrd', low), ('memrd', high), ('memrd', a),
              ('fetch', 0x34), ('memrd', m), ('memwr', m + 1),             # INC (HL)
              ('fetch', 0xDB), ('memrd', port), ('iord', b),
              ('fetch', 0xD3), ('memrd', port), ('iowr', n),
              ('fetch', 0xDD), ('fetch', 0x77), ('memrd', 0xFE), ('memwr', x),
              ('fetch', 0xC3), ('memrd', low), ('memrd', high), ('fetch', 0), ('fetch', 0)]
    word = asm(high << 8 | low, 4)
    lines = ['LD BC,' + word, 'LD A,(%s)' % word, 'INC (HL)',
             'IN A,(%s)' % asm(port), 'OUT (%s),A' % asm(port), 'LD (IX-2),A',
             'JP ' + word, 'NOP']
    operands = [('rop', a), ('rop', m), ('wop', m + 1), ('rop', b), ('wop', n), ('wop', x)]
    return cycles, lines, [(kind, '%02X' % v) for kind, v in operands]


def check(samples, cycles, lines, operands):
    channels = {'d%d' % k: k for k in range(8)}
    channels.update({name: 8 + k for k, name in enumerate(('m1', 'rd', 'wr', 'mreq', 'iorq'))})
    # No address lines: all 16 are read from a line that is always 0.
    channels.update({'a%d' % k: 13 for k in range(16)})
    fixed_decoder()
    ann = stack([(SIGROK_ID, {})], samples, RATE, channels)
    got = [named(SIGROK_ID, ann, 'memrd', 'memwr', 'iord', 'iowr'),
           [t for _, t in named(SIGROK_ID, ann, 'instr')], named(SIGROK_ID, ann, 'rop', 'wop'),
           named(SIGROK_ID, ann, 'warning')]
    # The last cycle is shown only when another one follows.
    want = [[('memrd' if k == 'fetch' else k, '%02X' % v) for k, v in cycles[:-1]], lines,
            operands, []]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_z80_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('z80')
    await b.load(2, 'z80/z80_control.cham', 1 / 15, outs=CONTROL)
    await b.load(3, 'z80/z80_data.cham', 1 / 15, base=0x40, outs=DATA, ins=DATA, push_bits=32)
    cycles, lines, operands = program(r)
    seen, supply = [], [v for k, v in cycles if not k.endswith('wr')]

    async def machine():
        """Memory and ports: data 150 ns after RD_N, away 20 ns after it. Takes
        a written byte when WR_N rises."""
        while True:
            await b.changed.wait()
            if not b.pin(RD) and not (b.pin(MREQ) and b.pin(IORQ)):
                await b.wait(0.15)
                byte = supply.pop(0)
                for k, p in enumerate(DATA):
                    b.drive(p, byte >> k & 1)
                await b.until(RD, 1)
                await b.wait(0.02)
                for p in DATA:
                    b.drive(p, None)
            elif not b.pin(WR):
                kind = 'memwr' if not b.pin(MREQ) else 'iowr'
                assert not b.pin(MREQ) or not b.pin(IORQ)
                await b.until(WR, 1)
                seen.append((kind, sum(b.pin(p) << k for k, p in enumerate(DATA))))
    await b.start(2, 3)
    await b.wait(1)
    cocotb.start_soon(machine())
    begin = b.us()
    for kind, byte in cycles:
        control, data = words(kind, byte)
        await b.put(3, [data])
        await b.put(2, [control])
        if not kind.endswith('wr'):
            assert await b.get(3, 1) == [byte], kind
    await b.wait(3)
    assert seen == [c for c in cycles if c[0].endswith('wr')], seen
    samples = b.samples(DATA + CONTROL, RATE, start=begin)
    check(samples, cycles, lines, operands)
    dut._log.info(refused(check, samples, cycles, lines[:-1] + ['HALT'], operands))
    fall = [t for t, v in b.edges(RD, begin)[1:] if not v][6]        # the byte of LD A,(nn)
    level = DATA[2]
    dut._log.info(refused(check, b.samples(DATA + CONTROL, RATE, start=begin,
                                           flip=[(level, fall + 0.3, fall + 1.2)]),
                          cycles, lines, operands))
