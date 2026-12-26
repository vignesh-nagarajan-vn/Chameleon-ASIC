"""Second test of programs/spdif. The program and its first test were not opened,
only the comment block at its top (docs/draw/second-tests.md).

Source: EBU Tech 3250. 2.2: sub-frames of 32 time slots, preamble Z once in a
block. 2.3: biphase mark. 2.4: the preambles, and "it is necessary for either set
to be decodable because a polarity reversal may occur in the connection". 6.3.3:
the data is right when an eye is open for half of a half cell."""

import cocotb

from test import reset
from blind_bench import Bench, rng, ui
from chameleon import host

PREAMBLES = dict(X='11100010', Y='11100100', Z='11101000')


def subframe(kind, value):
    """64 half cells after a low one. `value`: the slots 4 to 30, first in bit 0."""
    bits = [value >> k & 1 for k in range(27)]
    bits.append(sum(bits) & 1)
    cells = [int(c) for c in PREAMBLES[kind]]
    for bit in bits:
        first = 1 - cells[-1]
        cells += [first, first ^ bit]
    assert cells[-1] == 0               # even parity
    return cells


def values(cells):
    """The inverse for the half cells after a Z, whatever the polarity is."""
    found = []
    for k in range(0, len(cells) - 63, 64):
        part = cells[k:k + 64]
        found.append((part[:8], sum((a ^ b) << i for i, (a, b) in enumerate(zip(part[8::2], part[9::2])))))
    return found


async def receiver(dut, rate, pattern=0xE8):
    b = Bench(dut, await reset(dut))
    b.drive(ui(0), 0)
    prog = await b.load(1, 'spdif/spdif_rx.cham', 1 / 15, base=0x200)
    ring = prog.labels['ring']
    await b.spi.write(ring, [0] * 200)          # the memory model starts without values
    lane = host.LANE + 0x80
    await b.spi.write(lane + host.L_DIV, [round(60e6 / (rate * 128) * 256)])
    await b.spi.write(lane + host.L_CTRL, [host.lane_ctrl(), host.lane_sync(pattern, 8)])
    await b.spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=0)])
    await b.start(1)
    await b.wait(4)
    return b, ring


async def stream(b, r, rate, jitter, invert, sent, done):
    """Blocks of 9 frames, without an end. `sent` gets (start, sub-frames)."""
    half, start, n = 1e6 / (rate * 128), b.us(), 0
    while not done:
        block = []
        sent.append((b.us(), block))
        for f in range(9):
            for kind in 'Z' if f == 0 else 'X', 'Y':
                value = r.choice([0, (1 << 27) - 1, r.getrandbits(27), r.getrandbits(27), r.getrandbits(27)])
                block.append(value)
                level = None
                for cell in subframe(kind, value):
                    if cell != level:
                        await b.wait(max(.001, start + (n + r.uniform(-jitter, jitter)) * half - b.us()))
                        b.drive(ui(0), cell ^ invert)
                    level = cell
                    n += 1


async def run(dut, name, rate, jitter=0.0, invert=0, off=1.0):
    b, ring = await receiver(dut, rate)
    r, sent, done = rng(name), [], []
    length = 31                                 # words of 32 half cells: 15 and a half sub-frames
    line = cocotb.start_soon(stream(b, r, rate * off, jitter, invert, sent, done))
    await b.wait(30)                            # the first request comes in the middle of a block
    for turn in range(2):
        asked = b.us()
        await b.put(1, [length - 1])
        if invert and turn == 0:                 # what the README says: no block, so try the other pattern
            await b.wait(500)                   # two blocks of this stream
            assert not await b.rx_level(1)
            await b.spi.write(host.LANE + 0x80 + host.L_SYNC, [host.lane_sync(0x17, 8)])
            asked = b.us()
        await b.get(1, 1, 1200)
        cells = [w >> k & 1 for w in await b.spi.read(ring, length) for k in range(32)]
        got = values([int(c) ^ invert for c in PREAMBLES['Z']] + cells)
        kinds = [''.join(str(c ^ invert) for c in p) for p, _ in got]
        assert kinds == [PREAMBLES[k] for k in ('ZY' + 'XY' * 12)[:len(kinds)]], kinds
        assert all(bin(v).count('1') % 2 == 0 for _, v in got), 'parity'
        found = [v & (1 << 27) - 1 for _, v in got]
        assert found in [part[:len(found)] for t, part in sent if t > asked], [hex(v) for v in found]
    done.append(1)
    await line


@cocotb.test()
async def cross_spdif_jitter(dut):
    """44.1 kHz with edges up to 0.2 half cells off, sub-frames of all zeros and all
    ones, a request in the middle of a stream."""
    await run(dut, 'jitter', 44100, jitter=.2)


@cocotb.test()
async def cross_spdif_48k(dut):
    """48 kHz, and a sender that is 0.1 % fast."""
    await run(dut, '48k', 48000, off=1.001, jitter=.1)


@cocotb.test()
async def cross_spdif_polarity(dut):
    """The two wires are swapped. The host finds no block, and does what the README says."""
    await run(dut, 'polarity', 44100, invert=1)
