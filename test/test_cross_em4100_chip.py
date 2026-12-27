"""Cross test of programs/em4100 (sealed list #37), written without reading
the program or its first test.

Source: EM4100 data sheet of EM Microelectronic-Marin (2004), opened: 9 header
bits, ten rows of 4 bits with even parity, 4 column parity bits, a stop bit at
0, "when the last bit is sent, the chip will continue with the first bit". Its
figure of the Manchester polarity did not come through as text, so the
polarity is that of the README."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

HALF, SCALE = 256, 120         # us, 64 field clocks per bit
RX = ui(0)


def frame(code, data):
    rows = [(code << 32 | data) >> 36 - 4 * k & 15 for k in range(10)]
    bits = [1] * 9
    for row in rows:
        bits += [row >> 3 - k & 1 for k in range(4)] + [bin(row).count('1') & 1]
    column = 0
    for row in rows:
        column ^= row
    return bits + [column >> 3 - k & 1 for k in range(4)] + [0]


def halves(bits):
    return [v for bit in bits for v in ((1, 0) if bit else (0, 1))]


@cocotb.test()
async def cross_em4100_tag(dut):
    """Three tags, a new pair of words while the last one is sent. Every frame
    is whole. Frames of one tag follow each other without a gap."""
    b, r = Bench(dut, await reset(dut), scale=SCALE), rng('cross em tag')
    await b.load(0, 'em4100/em4100_tag.cham', HALF / 16, outs=[out(0)],
                 out_right=False, in_right=False)
    await b.start(0)
    tags = [(0xFF, 0xFFFFFFFF), (0, 1), (r.randrange(256), r.randrange(1 << 32))]
    for tag in tags:
        await b.put(0, tag)
        await b.wait(1.6 * 128 * HALF)
    await b.wait(1.5 * 128 * HALF)
    e = b.edges(out(0))
    first = next(t for (t, _), (_, lv) in zip(e[1:], e) if lv) - HALF
    seen, at, again = [], first, False
    while at + 128 * HALF < b.us():
        line = [[lv for t, lv in e if t <= at + (h + .5) * HALF][-1] for h in range(128)]
        found = [t for t in tags if halves(frame(*t)) == line]
        if not found and seen and not again:
            # The change of a tag may leave a pause. The next frame starts
            # half a bit before the next fall.
            at = next(z for (z, _), (_, lv) in zip(e[1:], e) if lv and z > at + 1) - HALF
            again = True
            continue
        assert found, 'at %.0f us: %s' % (at, ''.join(map(str, line[::2])))
        assert not again or found[0] not in seen, 'a gap inside one tag'
        if found[0] not in seen:
            seen.append(found[0])
        at, again = at + 128 * HALF, False
    assert seen == tags, seen


async def receiver(dut):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(RX, 0)
    await b.load(0, 'em4100/em4100_reader.cham', HALF / 32, ins=[RX],
                 out_right=False, in_right=False)
    await b.start(0)
    await b.wait(1000)
    return b


async def play(b, seq, half=HALF):
    for lv in seq:
        b.drive(RX, lv)
        await b.wait(half)
    b.drive(RX, 0)


async def collect(b, task):
    got = []
    while not task.done() or await b.rx_level(0):
        got += await b.get(0, await b.rx_level(0))
    return got


@cocotb.test()
async def cross_em4100_reader_two_tags(dut):
    """A tag taken away inside a frame and another put in its place, each from
    a random point of its frame, 3 % slow and fast. Each whole frame is read
    and nothing else is called good."""
    b, r = await receiver(dut), rng('cross em reader')
    tags = [(r.randrange(256), r.randrange(1 << 32)), (0x7F, 0xF7F7F7F7), (0, 0)]

    async def all_tags():
        for n, tag in enumerate(tags):
            line = halves(frame(*tag)) * 4
            at = r.randrange(2, 126)
            await play(b, line[at:3 * 128 + r.randrange(20, 100)], HALF * (1.03, .97, 1)[n])
            await b.wait(r.randrange(3, 9) * HALF)
    got = await collect(b, cocotb.start_soon(all_tags()))
    pairs = list(zip(got[::2], got[1::2]))
    good = [p for p in pairs if not p[0] & 0xFF00]
    assert good == [t for t in tags for _ in range(2)], [(hex(a), hex(d)) for a, d in pairs]


@cocotb.test()
async def cross_em4100_reader_errors(dut):
    """Two wrong bits in one row leave the row parity right: the columns must
    show it. The frame after a bad one is good."""
    b, tag = await receiver(dut), (0x5A, 0x1234C0DE)
    good, row = frame(*tag), 9 + 5 * 3
    bad = list(good)
    bad[row] ^= 1
    bad[row + 2] ^= 1
    par = list(good)
    par[row + 4] ^= 1
    task = cocotb.start_soon(play(b, halves(good[40:] + good + bad + good + par + good)))
    got = await collect(b, task)
    status, data = [w >> 8 for w in got[::2]], got[1::2]
    assert len(data) == 5, [hex(w) for w in got]
    assert status[0] == status[2] == status[4] == 0, status
    assert status[1] == 0b1010 << 1, status      # columns 1 and 3, rows right
    assert status[3] == 0x80, status
    assert data[0] == data[2] == data[3] == data[4] == tag[1], data


@cocotb.test()
async def cross_em4100_reader_uneven(dut):
    """A demodulator that makes every high level longer, or every low level.
    The one of the RDM630 module in sigrok's collection gives 320 us and 190 us
    where the tag sends 256 us twice."""
    b, r = await receiver(dut), rng('cross em uneven')

    async def tag(line, shift):
        """Every fall comes `shift` us late, or every rise if it is negative."""
        t, start = 0, b.us()
        for lv, after in zip(line, line[1:] + [0]):
            b.drive(RX, lv)
            t += HALF
            late = max(shift, 0) if lv and not after else max(-shift, 0) if after and not lv else 0
            await b.wait(start + t + late - b.us())
        b.drive(RX, 0)
    for shift in (75, -75, 65):
        for tag_number in ((r.randrange(256), r.randrange(1 << 32)), (0xFF, 0xFFFFFFFF), (0, 0)):
            line = halves(frame(*tag_number)) * 3
            got = await collect(b, cocotb.start_soon(tag(line[-40:] + line[:-100], shift)))
            assert got and set(zip(got[::2], got[1::2])) == {tag_number} and len(got) >= 4, (
                shift, tag_number, [hex(w) for w in got])
            await b.wait(3 * HALF)
