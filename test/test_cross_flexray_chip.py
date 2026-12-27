"""Second test of the two programs that programs/flexray uses. They and the first
test were not opened, only the README and the comment blocks at their top
(docs/draw/second-tests.md).

Source: FlexRay Protocol Specification 2.1 A. 3.2.1.1: start sequences and byte
start 10, end sequence 01, the line rests high. 3.2.2: a node accepts a start
sequence of 1 to gdTSSTransmitter + 1 low bits, because stars and drivers cut it.
gdTSSTransmitter is 3 to 15 bits. 4.2 to 4.5: header, header CRC and frame CRC."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui
from chameleon import host

BIT = .1


def crc(bits, width, poly, value):
    for bit in bits:
        top = value >> width - 1 & 1
        value = value << 1 & (1 << width) - 1
        if top ^ bit:
            value ^= poly
    return value


def msb(value, n):
    return [value >> n - 1 - k & 1 for k in range(n)]


def frame(ident, cycle, payload, channel=0, sync=1, startup=1):
    """The bytes of a frame, 4.1 to 4.5."""
    part = [sync, startup] + msb(ident, 11) + msb(len(payload) // 2, 7)
    bits = [0, 0, 1] + part + msb(crc(part, 11, 0x385, 0x1A), 11) + msb(cycle, 6)
    bits += [b for x in payload for b in msb(x, 8)]
    bits += msb(crc(bits, 24, 0x5D6DCB, [0xFEDCBA, 0xABCDEF][channel]), 24)
    return [sum(b << 7 - i for i, b in enumerate(bits[k:k + 8])) for k in range(0, len(bits), 8)]


def line(data, tss):
    return [0] * tss + [1] + [b for x in data for b in [1, 0] + msb(x, 8)] + [0, 1]


@cocotb.test()
async def cross_flexray_send(dut):
    """Start sequences of 3 and 15 bits: each edge within 1/8 bit of its place, and
    the line high before and after."""
    b, r = Bench(dut, await reset(dut)), rng('send')
    prog = await b.load(0, 'lfast/lfast_tx.cham', 1 / 15)
    await b.spi.write(host.LANE + host.L_DIV, [6 << 8])
    await b.spi.write(host.xbar_out_addr(0), [host.route(32, invert=True)])
    await b.start(0)
    await b.wait(4)
    for tss, payload in (3, b''), (15, bytes(8)), (7, r.randbytes(24)):
        start, bits = b.us(), line(frame(r.randrange(1, 2048), 5, payload), tss)
        words = host.line_order_words([1 - x for x in bits])        # the pin is inverted
        await b.spi.write(prog.labels['frame'], words)
        await b.put(0, [len(words) - 1])
        await b.wait(len(bits) * BIT + 12)
        edges = b.edges(out(0), start)
        assert edges[0][1] == 1 and edges[-1][1] == 1
        begin, level, wanted = edges[1][0], 1, []
        for k, bit in enumerate(bits):
            if bit != level:
                wanted.append((k * BIT, bit))
            level = bit
        assert [e[1] for e in edges[1:]] == [w[1] for w in wanted]
        assert max(abs(t - begin - u) for (t, _), (u, _) in zip(edges[1:], wanted)) < BIT / 8


async def receiver(dut, pattern, bits):
    b = Bench(dut, await reset(dut))
    b.drive(ui(0), 1)
    prog = await b.load(1, 'spdif/spdif_rx.cham', 1 / 15, base=0x200)
    await b.spi.write(prog.labels['ring'], [0] * 100)       # the memory model starts without values
    lane = host.LANE + 0x80
    await b.spi.write(lane + host.L_DIV, [6 << 8])
    await b.spi.write(lane + host.L_CTRL, [host.lane_ctrl(), host.lane_sync(pattern, bits)])
    await b.spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=0)])
    await b.start(1)
    await b.wait(4)
    return b, prog.labels['ring']


async def receive(dut, name, cases, pattern=0b0110, bits=4):
    """`cases`: length of the start sequence, rate of the sender, high bits after
    the start sequence (2 is right, 3.2.6.3 allows 1 and 3)."""
    b, ring = await receiver(dut, pattern, bits)
    r = rng(name)
    for tss, off, high in cases:
        data = frame(r.randrange(1, 2048), r.randrange(64), r.randbytes(2 * r.randrange(0, 12)), r.randrange(2))
        wave = line(data, tss)
        assert wave[tss:tss + 3] == [1, 1, 0]
        wave[tss:tss + 2] = [1] * high
        words = -(-(len(wave) - tss - high - 1) // 32)
        await b.put(1, [words - 1])
        await b.wait(2)
        start = b.us()
        for k, level in enumerate(wave + [1] * 40):         # 11 bits of idle, and time for the last word
            b.drive(ui(0), level)
            await b.wait(start + (k + 1) * BIT / off - b.us())
        await b.get(1, 1, 60)
        got = []
        for k in range(words):
            got += await b.spi.read(ring + k)
        cells = [w >> k & 1 for w in got for k in range(32)]
        read = []
        for k in range(len(data)):
            part = cells[10 * k:10 * k + 10]
            read.append(sum(x << 7 - i for i, x in enumerate(part[:8])))
            assert part[8:] == ([1, 0] if k < len(data) - 1 else [0, 1]), (tss, off, k, part)
        assert read == data, (tss, off, bytes(read).hex(), bytes(data).hex())


@cocotb.test()
async def cross_flexray_receive(dut):
    """Start sequences of 3 to 16 bits, and a sender 0.3 % fast and
    slow: both nodes may be 0.15 % off (cClockDeviationMax)."""
    await receive(dut, 'receive', [(3, 1, 2), (15, 1, 2), (16, 1, 2), (8, 1.003, 2), (8, .997, 2), (5, 1, 2)])


@cocotb.test()
async def cross_flexray_receive_cut(dut):
    """Start sequences that the network has cut to 1 and 2 bits (3.2.2)."""
    await receive(dut, 'cut', [(2, 1, 2), (1, 1, 2), (4, 1, 2)])


@cocotb.test()
async def cross_flexray_receive_close(dut):
    """Two frames with 5 us between them, the second to another place in memory.
    The host gives both orders before the first frame."""
    b, ring = await receiver(dut, 0b0110, 4)
    r = rng('close')
    data = [frame(r.randrange(1, 2048), 9, r.randbytes(16)) for _ in range(2)]
    words = 8
    await b.put(1, [words - 1, words - 1 | words << 16])
    await b.wait(2)
    start, k = b.us(), 0
    for wave in line(data[0], 5) + [1] * 50, line(data[1], 5) + [1] * 40:
        for level in wave:
            b.drive(ui(0), level)
            k += 1
            await b.wait(start + k * BIT - b.us())
    await b.get(1, 2, 60)
    for n, want in enumerate(data):
        got = []
        for k in range(words):
            got += await b.spi.read(ring + n * words + k)
        cells = [w >> k & 1 for w in got for k in range(32)]
        assert [sum(x << 7 - i for i, x in enumerate(cells[10 * k:10 * k + 8]))
                for k in range(len(want))] == want, n
