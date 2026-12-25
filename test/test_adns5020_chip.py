"""The ADNS-5020 mouse sensor through the chip pins (public draw #22), SPI
with one data line, against a register model of the bench."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, number, bits, rng, stack, named, refused, pull_up

SIGROK_ID = 'adns5020'
RATE = 16e6
SCK, SDIO, CS = bidir(0), bidir(1), bidir(2)
PINS = (SCK, SDIO, CS)
NAMES = {0x00: 'Product_ID', 0x02: 'Motion', 0x03: 'Delta_X', 0x04: 'Delta_Y',
         0x0D: 'Mouse_Control', 0x3A: 'Chip_Reset'}


def check(samples, want):
    """want: ('read' or 'write', register, value)."""
    ann = stack([('spi', {'cpol': 1, 'cpha': 1}), (SIGROK_ID, {})], samples, RATE,
                {'clk': 0, 'mosi': 1, 'cs': 2})
    lines = [(kind, '%s: %s' % (NAMES[reg], '%d' % v if kind == 'read' else '%#x' % v))
             for kind, reg, v in want]
    got = named(SIGROK_ID, ann)
    assert got == lines, (got, lines)


async def sensor(b, regs):
    """Takes bits at the rising edge, changes SDIO 120 ns (tDLY) after the
    falling one and lets go of it 500 ns after CS_N. It wants 4 us (tSRAD)
    between address and read data, CS_N low for 20 us after a write
    (tSCLK-NCS), and 20 us (tSWR) or 30 us (tSWW) after a write to the last
    address or data bit of the next command."""
    written = -99
    while True:
        await b.until(CS, 0)
        got, end = [], None
        while len(got) < 16:
            await b.until(SCK, 0)
            if len(got) == 8:
                assert b.us() - end >= 4, 'read too early'
            if len(got) >= 8 and not got[0]:
                await b.wait(0.12)
                b.drive(SDIO, bits(regs[number(got[1:8])], 8)[len(got) - 8])
            await b.until(SCK, 1)
            got.append(b.pin(SDIO))
            if len(got) == 8 + 8 * got[0]:
                assert b.us() - written >= (30 if got[0] else 20), 'too early after a write'
            if len(got) == 8 and not got[0]:
                end = b.us()
            elif len(got) == 8:
                end = b.us() - 4
        if got[0]:
            regs[number(got[1:8])] = number(got[8:])
            written = b.us()
        await b.until(CS, 1)
        if got[0]:
            assert b.us() - written >= 20, 'CS_N rose too early after a write'
        else:
            await b.wait(0.5)
        b.drive(SDIO, None)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_adns5020_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('adns5020')
    pull_up(b, CS)
    b.drive(SDIO, None)
    regs = {0x00: 0x12, 0x02: 0x80, 0x03: r.randrange(256), 0x04: r.randrange(256), 0x0D: 0,
            0x3A: 0}
    await b.load(1, 'adns5020/spi_3wire.cham', 0.25, outs=PINS, ins=PINS, out_right=False,
                 in_right=False, out_base=1, in_base=1)
    await b.start(1)
    await b.wait(5)
    b.begin = b.us()
    cocotb.start_soon(sensor(b, regs))

    def write(reg, value):
        return 15 << 24 | (0x80 | reg) << 8 | value

    def read(reg):
        return 7 << 24 | 8 << 16 | reg << 8
    control = r.randrange(256)
    cocotb.start_soon(b.put(1, [write(0x3A, 0x5A), read(0x00), write(0x0D, control), read(0x02),
                                read(0x03), read(0x04), read(0x0D)]))
    got = await b.get(1, 5)
    assert got == [regs[k] for k in (0x00, 0x02, 0x03, 0x04, 0x0D)] and got[-1] == control, got
    assert regs[0x3A] == 0x5A and b.fights == 0
    await b.wait(3)
    want = [('write', 0x3A, 0x5A), ('read', 0x00, 0x12), ('write', 0x0D, control),
            ('read', 0x02, 0x80), ('read', 0x03, regs[3]), ('read', 0x04, regs[4]),
            ('read', 0x0D, control)]
    samples = b.samples(PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('read', 0x0D, control ^ 1)]))
    rise = [t for t, v in b.edges(SCK) if v][-4]
    dut._log.info(refused(check, b.samples(PINS, RATE, flip=[(SDIO, rise - 0.2, rise + 0.2)]),
                          want))
