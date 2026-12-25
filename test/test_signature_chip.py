"""Signature analysis through the chip pins (public draw #30): the chip is the
signature analyser of a bench circuit, and in the second test the circuit."""

import cocotb

from test import reset
from draw_bench import DrawBench, ui, bidir, rng, stack, named, refused

SIGROK_ID = 'signature'
RATE = 12e6
START, STOP, CLOCK, DATA = PROBES = ui(0), ui(1), ui(2), ui(3)
PATTERN = bidir(0), bidir(1), bidir(2), bidir(3)
CHANNELS = {'start': 0, 'stop': 1, 'clk': 2, 'data': 3}
LETTERS = '0123456789ACFHPU'
# The worked example of HP AN 222-2, page 4, figure 2.
EXAMPLE, EXAMPLE_SIGNATURE = '11111100000111111111', 'H953'


def letters(word):
    """The signature from a register with the newest bit in bit 0: hex with
    other letters above 9."""
    return ''.join(LETTERS[word >> n & 15] for n in (12, 8, 4, 0))


def signature(data):
    """16-bit register with feedback from bits 7, 9, 12 and 16, counted from 1
    at the input."""
    reg = [0] * 16                             # reg[0] is the newest bit
    for v in data:
        reg = [v ^ reg[6] ^ reg[8] ^ reg[11] ^ reg[15]] + reg[:15]
    return letters(sum(v << k for k, v in enumerate(reg)))


# The option is 'f' and not 'falling': the Python port of sigrok knows only the
# short names in wait(), and takes every sample as an edge with the long one.
def check(samples, want):
    got = [t for n, t in named(SIGROK_ID, stack([(SIGROK_ID, {'clk_edge': 'f'})], samples,
                                                RATE, CHANNELS))
           if n == 'signature']
    assert got == want, (got, want)


async def analyser(b, engine, pins, base=0):
    """sig_analyser on DATA, START, STOP, CLOCK."""
    start, stop, clock, data = pins
    await b.load(engine, 'signature/sig_analyser.cham', 1 / 15, base=base,
                 ins=(data, start, stop, clock), in_right=False)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_signature_analyser_and_negative(dut):
    """Gates of different length at 900 kHz. Levels change at the rising edge."""
    b, r = DrawBench(dut, await reset(dut)), rng('analyser')
    for pin in PROBES:
        b.drive(pin, 0)
    await analyser(b, 1, PROBES)
    await b.start(1)
    gates = [[r.randrange(2) for _ in range(n)] for n in (20, 64, r.randrange(100, 180))]
    gates += [[1] * 16, [int(c) for c in EXAMPLE]]
    reader = cocotb.start_soon(b.get(1, len(gates)))
    half = 0.5 / 0.9

    async def clock(start, stop, data):
        b.drive(CLOCK, 1)
        for pin, level in ((START, start), (STOP, stop), (DATA, data)):
            b.drive(pin, level)
        await b.wait(half)
        b.drive(CLOCK, 0)
        await b.wait(half)
    for gate in gates:
        for _ in range(3):
            await clock(0, 0, r.randrange(2))
        for k, v in enumerate(gate):
            await clock(k < 5, 0, v)
        await clock(0, 1, r.randrange(2))
    want = [signature(g) for g in gates]
    assert want[-1] == EXAMPLE_SIGNATURE
    got = await reader
    assert [letters(w) for w in got] == want, (got, want)
    samples = b.samples(PROBES, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, [want[1]] + want[1:]))
    fall = [t for t, v in b.edges(CLOCK) if not v][3 + 7]
    dut._log.info(refused(check, b.samples(PROBES, RATE,
                                           flip=[(DATA, fall - 0.2, fall + 0.2)]), want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_signature_stimulus(dut):
    """The chip makes the patterns of a circuit under test and analyses them
    with another engine on the same wires."""
    b, r = DrawBench(dut, await reset(dut)), rng('stimulus')
    await b.load(2, 'signature/sig_stimulus.cham', 0.2, base=0x40, outs=PATTERN)
    await analyser(b, 1, PATTERN)
    await b.start(1, 2)
    data = [r.randrange(2) for _ in range(28)]
    items = [r.randrange(2) << 3] * 2 + [1 | v << 3 for v in data] + [2]
    items += [0] * (-len(items) % 4)
    for _ in range(2):                         # a loop gives the same signature again
        await b.put(2, [sum(v << 8 * k for k, v in enumerate(items[n:n + 4]))
                        for n in range(0, len(items), 4)])
    want = [signature(data)] * 2
    got = await b.get(1, 2)
    assert [letters(w) for w in got] == want
    await b.wait(5)
    check(b.samples(PATTERN, RATE), want)
