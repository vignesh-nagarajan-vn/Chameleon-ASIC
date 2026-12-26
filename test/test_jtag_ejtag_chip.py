"""MIPS EJTAG through the chip pins (public draw #58): the chip is the probe.
It reads the ID registers and serves two processor accesses."""

import cocotb

from test import reset
from draw_bench import DrawBench, rng, stack, named, refused
from draw_links import JtagLink, jtag_tap, JTAG_PINS, JTAG_CHANNELS

SIGROK_ID = 'jtag_ejtag'
RATE = 20e6
IDCODE, IMPCODE, ADDRESS, DATA, CONTROL = 0x01, 0x03, 0x08, 0x09, 0x0A
PRNW, PRACC, PROBEN, PROBTRAP, DM = 1 << 19, 1 << 18, 1 << 15, 1 << 14, 1 << 3
TEXT = {IDCODE: 'IDCODE: Select Device Identification (ID) register (0x01)',
        IMPCODE: 'IMPCODE: Select Implementation register (0x03)',
        ADDRESS: 'ADDRESS: Select Address register (0x08)',
        DATA: 'DATA: Select Data register (0x09)',
        CONTROL: 'CONTROL: Select EJTAG Control register (0x0A)'}
REGISTER = {IDCODE: 'DEVICE_ID', IMPCODE: 'IMPLEMENTATION', ADDRESS: 'ADDRESS', DATA: 'DATA',
            CONTROL: 'CONTROL'}


def lsb(value, n):
    return [value >> k & 1 for k in range(n)]


def value(bits):
    return sum(v << k for k, v in enumerate(bits))


class Core:
    """A core in debug mode. `accesses` are what it wants from the probe:
    (address, None) for a fetch or (address, data) for a store."""
    ir_length, ir_capture = 5, 0b00001

    def __init__(self, ident, implementation, accesses):
        self.read = {IDCODE: ident, IMPCODE: implementation}
        self.queue, self.data, self.served = list(accesses), 0, []

    def reset(self):
        pass

    def capture(self, ir):
        address, data = self.queue[0] if self.queue else (0, None)
        if ir == ADDRESS:
            return lsb(address, 32)
        if ir == DATA:
            return lsb(data or 0, 32)
        if ir == CONTROL:
            return lsb(PROBEN | PROBTRAP | DM | (PRACC if self.queue else 0)
                       | (PRNW if data is not None else 0), 32)
        return lsb(self.read.get(ir, 0), 32 if ir in self.read or ir is None else 1)

    def update(self, ir, bits):
        if ir == DATA:
            self.data = value(bits)
        elif ir == CONTROL and self.queue and not value(bits) & PRACC:
            address, data = self.queue.pop(0)
            self.served.append((address, self.data if data is None else data))


def check(samples, want):
    ann = stack([('jtag', {}), (SIGROK_ID, {})], samples, RATE, JTAG_CHANNELS)
    got = [[t for _, t in named(SIGROK_ID, ann, 'instruction')],
           [t for _, t in named(SIGROK_ID, ann, *(v.lower() for v in REGISTER.values()))],
           [t for _, t in named(SIGROK_ID, ann, 'pracc')]]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_jtag_ejtag_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('ejtag')
    ident, implementation = r.randrange(1 << 31) << 1 | 1, 0x60414000 | r.randrange(1 << 8)
    fetch, store = 0xFF200200, 0xFF200000 | r.randrange(1 << 7) << 2
    opcode, word = r.randrange(1 << 32), r.randrange(1 << 32)
    core = Core(ident, implementation, [(fetch, None), (store, word)])
    cocotb.start_soon(jtag_tap(b, core))
    link = await JtagLink(b).open(2.5)
    scans, want = [], [[], [], []]

    def scan(register, data=0):
        scans.extend([('ir', lsb(register, 5)), ('dr', lsb(data, 32))])
        want[0].append(TEXT[register])
        # sigrok shows a data scan only at the next one, under the name of that.
        want[1].extend([REGISTER[register]] if len(scans) > 2 else [])
    wait, done = PROBEN | PROBTRAP | PRACC, PROBEN | PROBTRAP
    for step in ((IDCODE,), (IMPCODE,), (CONTROL, wait), (ADDRESS,), (DATA, opcode),
                 (CONTROL, done), (CONTROL, wait), (ADDRESS,), (DATA, 0xFFFFFFFF),
                 (CONTROL, done), (CONTROL, wait)):
        scan(*step)
    got = [value(bits) for bits in (await link.scans(scans))[1::2]]
    status = PROBEN | PROBTRAP | DM
    assert got == [ident, implementation, status | PRACC, fetch, 0, status | PRACC,
                   status | PRACC | PRNW, store, word, status | PRACC | PRNW, status], [hex(v) for v in got]
    assert core.served == [(fetch, opcode), (store, word)]
    want[2] = ['PrAcc: Load/Fetch, A: 0x%08X, D: 0x%08X' % (fetch, opcode),
               'PrAcc: Store, A: 0x%08X, D: 0x%08X' % (store, word)]
    samples = b.samples(JTAG_PINS, RATE)
    check(samples, want)
    wrong = want[:2] + [[t.replace('Store', 'Load/Fetch') for t in want[2]]]
    dut._log.info(refused(check, samples, wrong))
    # A bit of the store's data that is wrong on TDO, in the ninth step. A step is 48 clocks.
    rise = [t for t, v in b.edges(JTAG_PINS[0]) if v][6 + 8 * 48 + 11 + 3 + 9]
    dut._log.info(refused(check, b.samples(JTAG_PINS, RATE,
                                           flip=[(JTAG_PINS[3], rise - 0.1, rise + 0.1)]), want))
