"""Second test of programs/maple_bus. The programs and their first test were not
opened, only the comment blocks at their top (docs/draw/second-tests.md).

Source: "Maple Bus Wire Protocol" by M. Comstedt. A falling edge on one pin means
a valid bit on the other one, which stays for at least 1/4 us. Start: pin 1 low,
four low pulses on pin 5, pin 1 high, pin 5 low. End: the bits 1, 0, 0 in the
phases 2, 1, 1. Groups of 4 bytes, the last byte first, highest bit first, then
one byte with the XOR of all."""

import cocotb

from functools import reduce
from test import reset
from blind_bench import Bench, bidir, rng
from chameleon import host

A, B = bidir(0), bidir(1)       # SDCKA is pin 1, SDCKB pin 5
EPS = .02


def frame_words(data):
    """`data` in the order of the memory of a Dreamcast: 4 bytes, the last first."""
    words = [int.from_bytes(bytes(data[k:k + 4]), 'little') for k in range(0, len(data), 4)]
    return words + [reduce(lambda x, y: x ^ y, data)]


async def sender(dut):
    b = Bench(dut, await reset(dut), od=(A, B))
    prog = await b.load(0, 'maple_bus/maple_tx.cham', 1 / 15, outs=[A, B], out_right=False, pull_bits=16)
    await b.spi.write(host.engine_addr(0, host.CFG0), [prog.labels['start']])
    await b.start(0)
    return b, prog.labels['frame']


def frames(b, start):
    """The bytes of each frame between two idle times of the lines."""
    rows = [(t / 1e6, v >> A & 1, v >> B & 1) for t, v in b.trace if t / 1e6 >= start]
    found, falls, state = [], None, 'idle'
    for k in range(1, len(rows)):
        (_, a, c), (t, a2, c2) = rows[k - 1], rows[k]
        if (a, c) == (a2, c2):
            continue
        # Only a fall says something. Both lines may rise at once
        assert a == a2 or c == c2 or a2 and c2, 'both lines move at %.2f us' % t
        if a > a2 or c > c2:
            clock = 'A' if a > a2 else 'B'
            other = rows[k][2 if clock == 'A' else 1]
            if falls is None:
                assert clock == 'A', 'a start without pin 1'
                falls = []
            # The data stays 1/4 us: no edge of the other line. No time is given for the start
            for u, a3, c3 in rows[k + 1:k + 9] if len(falls) > 5 else []:
                if u - t >= .25 - EPS:
                    break
                assert (c3 if clock == 'A' else a3) == other, \
                    'data moves %.2f us after the fall of %s, edge %d' % (u - t, clock, len(falls))
            falls.append((clock, other))
        idle = rows[k + 1][0] - t > 2 if k + 1 < len(rows) else True
        if idle and falls is not None:
            assert a2 and c2, 'the lines rest at %d %d' % (a2, c2)
            assert falls[:6] == [('A', 1)] + [('B', 0)] * 4 + [('B', 1)], falls[:7]
            assert falls[-3:] == [('B', 1), ('A', 0), ('A', 0)], falls[-4:]
            bits = falls[6:-3]
            assert [c for c, _ in bits] == ['A', 'B'] * (len(bits) // 2) and len(bits) % 8 == 0, len(bits)
            found.append([sum(bits[k + i][1] << 7 - i for i in range(8)) for k in range(0, len(bits), 8)])
            falls = None
    return found


def on_wire(data):
    return [x for k in range(0, len(data), 4) for x in data[k:k + 4][::-1]] + [reduce(lambda x, y: x ^ y, data)]


@cocotb.test()
async def cross_maple_send(dut):
    """1 word, all ones, all zeros, random ones and 40 words."""
    b, r = await sender(dut), rng('send')
    b, address = b
    await b.wait(5)
    start, sent = b.us(), []
    for data in ([0] * 4, [255] * 4, [1, 2, 4, 128], [0x55, 0xAA] * 4, r.randbytes(20), r.randbytes(160)):
        words = frame_words(list(data))
        await b.spi.write(address, words)
        await b.put(0, [len(words) - 2])
        await b.wait(len(data) * 4 + 30)
        sent.append(on_wire(list(data)))
    assert frames(b, start) == sent


async def listener(dut, bases=(0x100, 0x200)):
    b = Bench(dut, await reset(dut), od=(A, B))
    rings = []
    for engine, base, pins in (0, bases[0], (A, B)), (1, bases[1], (B, A)):
        prog = await b.load(engine, 'maple_bus/maple_rx.cham', 1 / 15, base=base, ins=pins, in_base=1, in_right=False)
        rings.append(prog.labels['ring'])
        await b.spi.write(rings[-1], [0] * 65)     # the memory model starts without values
    await b.start(0, 1)
    await b.wait(8)
    return b, rings


async def send(b, data, phase=.5, sync=.5, sample=.2, hold=.25):
    """A partner as the document has it."""
    async def low(line, wait):
        b.drive(line, 0)
        await b.wait(wait)

    async def up(line, wait):
        b.drive(line, 1)
        await b.wait(wait)
    await low(A, sync / 2)
    for _ in range(4):
        await low(B, sync / 2)
        await up(B, sync / 2)
    await up(A, sync / 2)
    await low(B, sync / 2)
    bits = [x >> k & 1 for x in on_wire(data) for k in range(7, -1, -1)]
    pair = A, B
    for bit in bits:
        clock, line = pair
        b.drive(line, bit)              # it was low
        await b.wait(sample)
        await low(clock, hold)
        b.drive(line, 1)
        await b.wait(phase - sample - hold)
        pair = line, clock
    # Phase 1 is next, A high and B low. The end has 1 in phase 2, then two in phase 1
    await up(A, .25)
    b.drive(B, 1)
    await b.wait(.25)
    await low(B, .25)
    await low(A, .25)
    await up(A, .25)
    await low(A, .25)
    await up(A, .25)
    b.drive(B, 1)


class Reader:
    """The host: it takes the bits of both engines out of their rings."""

    def __init__(self, b, rings):
        self.b, self.rings, self.at = b, rings, [0, 0]

    async def frame(self):
        halves = []
        for engine, ring in enumerate(self.rings):
            word = (await self.b.get(engine, 1, 400))[0]
            end, free = word >> 5 & 63, word & 31
            words = []
            while self.at[engine] != end:
                words += await self.b.spi.read(ring + self.at[engine])
                self.at[engine] = (self.at[engine] + 1) % 64
            bits = [w >> k & 1 for w in words[:-1] for k in range(31, -1, -1)]
            halves.append(bits + [words[-1] >> k & 1 for k in range(31 - free, 0, -1)])      # not the extra bit
        first, second = halves
        # Start 1 in phase 1, 00001 in phase 2. End 1 in phase 2, 00 in phase 1
        assert first[:1] == [1] and first[-2:] == [0, 0], first
        assert second[:5] == [0, 0, 0, 0, 1] and second[-1:] == [1], second
        bits = [x for pair in zip(first[1:-2], second[5:-1]) for x in pair]
        assert len(first) - 3 == len(second) - 6 == len(bits) / 2
        return [sum(bits[k + i] << 7 - i for i in range(8)) for k in range(0, len(bits), 8)]


@cocotb.test()
async def cross_maple_receive(dut):
    """Frames with the timing of the document, slower, with short and long start
    pulses, 6 us apart, 38 words of each ring in all. chip_maple_ring_end goes over
    the end of the ring."""
    r = rng('receive')
    frames_ = [bytes(4), b'\xff' * 4] + [r.randbytes(4 * n) for n in (1, 2, 3, 7, 8, 9, 30, 1)]
    await receive(dut, frames_, [dict(), dict(phase=.8, hold=.4), dict(sync=.3), dict(sync=.55),
                                 dict(phase=.6, sample=.05, hold=.5)])


@cocotb.test()
async def cross_maple_receive_long_start(dut):
    """Start pulses of 0.8 and 1 us. The document asks for about 0.5 us, "although
    both shorter and longer cycles seem common"."""
    await receive(dut, [b'\x12\x34\x56\x78', bytes(range(8))], [dict(sync=.8), dict(sync=1)])


async def receive(dut, frames_, styles):
    b, rings = await listener(dut)
    reader = Reader(b, rings)
    for n, data in enumerate(frames_):
        style = styles[n % len(styles)]
        await send(b, list(data), **style)
        assert await reader.frame() == on_wire(list(data)), n
        await b.wait(6)
