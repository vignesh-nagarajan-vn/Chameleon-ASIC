"""A 93C46 EEPROM through the chip pins (public draw #48): the chip is the
controller and the memory on the same four wires."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, rng, stack, named, refused
from test_microwire_chip import command, words, READ, WRITE, ERASE, EWEN, EWDS, WRAL

SIGROK_ID = 'eeprom93xx'
RATE = 15e6
SK, SI, SO, CS = LINES = tuple(bidir(k) for k in range(4))
OPTIONS = {'addresssize': 6, 'wordsize': 16}


def check(samples, want):
    got = named(SIGROK_ID, stack([('microwire', {}), (SIGROK_ID, OPTIONS)], samples, RATE,
                                 {'cs': 3, 'sk': 0, 'si': 1, 'so': 2}))
    assert got == want, (got, want)


def said(title, address=None, si=None, so=()):
    return [('si-data', title)] + ([('si-data', 'Address: 0x%04x' % address)]
                                   if address is not None else []) + (
        [('si-data', 'Data: 0x%04x' % si)] if si is not None else []) + [
        ('so-data', 'Data: 0x%04x' % v) for v in so]


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_eeprom93xx_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('eeprom93xx')
    memory = await b.load(2, 'microwire/microwire_eeprom.cham', 1 / 15, base=0x100,
                          outs=(None, None, SO, None), ins=LINES, out_right=False, in_right=False,
                          out_base=2, in_base=1)
    mem = [r.randrange(1 << 16) for _ in range(64)]
    await b.spi.write(memory.labels['mem'], mem + [0])
    await b.load(3, 'microwire/microwire_controller.cham', 1 / 15, outs=(SK, SI, None, CS),
                 ins=LINES, out_right=False, in_right=False, out_base=1, in_base=2, side_base=0)
    await b.start(2, 3)
    await b.wait(2)
    b.begin = b.us()
    a, c = r.sample(range(64), 2)
    new, fill = r.randrange(1 << 16), r.randrange(1 << 16)
    todo = [(command(WRITE, a, new ^ 0xFFFF), 0, False),        # locked at power-up
            (command(READ, a), 1, False), (command(0, EWEN), 0, False),
            (command(WRITE, a, new), 0, True), (command(ERASE, c), 0, True),
            (command(READ, a), 1, False), (command(READ, c), 1, False),
            (command(0, WRAL, fill), 0, True), (command(READ, c), 1, False),
            (command(0, EWDS), 0, False)]
    cocotb.start_soon(b.put(3, [w for cmd, n, s in todo for w in words(cmd, n, status=s)]))
    got = await b.get(3, 7)
    await b.wait(40)
    assert [got[0]] + got[3:5] + got[6:] == [mem[a], new, 0xFFFF, fill], got
    assert not any(w & 4 for w in got[1:3] + got[5:6]), 'the memory stayed busy'
    want = (said('Write word', a, new ^ 0xFFFF) + said('Read word', a, so=[mem[a]])
            + said('Write enable') + said('Write word', a, new) + said('Erase word', c)
            + said('Read word', a, so=[new]) + said('Read word', c, so=[0xFFFF])
            + said('Write all memory', si=fill) + said('Read word', c, so=[fill])
            + said('Write disable'))
    samples = b.samples(LINES, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + said('Write enable')))
    at = [t for t, v in b.edges(SK, b.begin)[1:] if v][15]       # a bit of the first word
    dut._log.info(refused(check, b.samples(LINES, RATE, flip=[(SI, at - 0.2, at + 0.2)]), want))
