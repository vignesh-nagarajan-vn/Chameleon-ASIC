"""Cross test of programs/dcf77, written without reading the program or its
first test (docs/prereg/cross-test-brief.md). Source: ITU-R TF.583 and other
descriptions of the code through search extracts only (0.1 s is 0, 0.2 s is 1,
no marker in second 59, 61 s minute with a 0.1 s marker in second 59), and the
program's README."""

import cocotb

from test import reset
from blind_bench import Bench, out, ui, rng

SCALE = 60000
S = 1e6                                      # protocol us in a second


async def setup(dut, source, reader):
    b = Bench(dut, await reset(dut), scale=SCALE)
    if source:
        await b.load(0, 'dcf77/dcf77_source.cham', 4000, outs=[out(0)], autopull=True,
                     side_base=0)
    if reader:
        await b.load(2, 'dcf77/dcf77_receiver.cham', 4000, base=0x200, ins=[ui(0)],
                     in_right=True, in_base=0)
    await b.start(*([0] if source else []) + ([2] if reader else []))
    return b


def unpack(first, second):
    """(pulse count code, seconds 0 to 58)."""
    return first >> 27, second | (first & 0x7FFFFFF) << 32


@cocotb.test()
async def cross_dcf77_receiver_faults(dut):
    """A start in the middle of a minute, a spike of 20 ms in a pause, pulses of
    80 and 220 ms, then a minute whose marker is filled by an extra pulse, and a
    good minute after it."""
    r = rng('receiver')
    b = await setup(dut, False, True)
    got = []

    async def host_side():
        while True:
            got.extend(await b.get(2, 2, timeout=1e12))
    cocotb.start_soon(host_side())

    async def second(bit, low=0, spike=False):
        width = low or (0.2 if bit else 0.1)
        b.drive(ui(0), 1)
        await b.wait(width * S)
        b.drive(ui(0), 0)
        if spike:
            await b.wait(0.3 * S)
            b.drive(ui(0), 1)
            await b.wait(0.02 * S)
            b.drive(ui(0), 0)
            await b.wait((0.68 - width) * S)
        else:
            await b.wait((1 - width) * S)

    for _ in range(9):                       # the end of a minute
        await second(1)
    await b.wait(S)
    a = r.getrandbits(59)
    for i in range(59):
        bit = a >> i & 1
        await second(bit, low=(0.22 if bit else 0.08) if i % 3 == 0 else 0, spike=i % 7 == 5)
    await b.wait(S)
    c = r.getrandbits(59)
    for i in range(59):
        await second(c >> i & 1)
    await b.wait(S)
    await second(0)                          # the marker of the next minute
    await b.wait(1.5 * S)
    minutes = [unpack(*p) for p in zip(got[::2], got[1::2])]
    if minutes[0][0] == 0:                   # the nine seconds, marked as no minute
        minutes.pop(0)
    assert minutes[:2] == [(27, a), (27, c)], [(k, hex(v)) for k, v in minutes]


@cocotb.test()
async def cross_dcf77_source_late_words(dut):
    """Words that come after the minute has ended: the source must stay silent,
    then send a whole minute in step with its own seconds. A leap second."""
    r = rng('source')
    b = await setup(dut, True, False)
    mins = [r.getrandbits(59) for _ in range(2)]

    def words(bits, leap):
        return [leap | (bits & 0x7FFFFFFF) << 1, bits >> 31]
    await b.put(0, words(mins[0], 1))
    await b.wait(61 * S + 3.4 * S)
    assert not b.pin(0)
    await b.put(0, words(mins[1], 0))
    await b.wait(60 * S)
    rises = [t for t, v in b.edges(0) if v and t > b.begin]
    widths = [w for v, w in b.pulses(0) if v]
    assert len(rises) == len(widths) == 60 + 59, len(rises)
    bits = [int(w > 0.15 * S) for w in widths]
    want = [m >> i & 1 for m, n in ((mins[0], 60), (mins[1], 59)) for i in range(n)]
    assert bits == want
    assert all(abs(w - (0.2 if x else 0.1) * S) < 5000 for w, x in zip(widths, bits))
    for part in (rises[:60], rises[60:]):
        assert all(abs(q - p - S) < 5000 for p, q in zip(part, part[1:]))
    assert rises[60] - rises[59] > 1.9 * S
