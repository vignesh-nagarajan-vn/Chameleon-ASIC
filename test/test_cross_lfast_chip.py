"""Second test of programs/lfast. The programs and their first test were not
opened, only the comment blocks at their top (docs/draw/second-tests.md).

Source: Infineon TC3xx user's manual part 2, 35.7.3.2.5 and 35.7.3.3: 16 bits of
sync (figure 406, a frame starts with a rising edge), 8 bits of header, 8 to 288
bits of payload (table 316), highest bit first. At least one 0 between two frames.
Neither side may assume that the other one keeps its phase between frames. A 1
right after the last bit asks for sleep mode."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui
from chameleon import host

SYNC = 0xA84B
SIZES = {8: 0, 32: 1, 64: 2, 96: 3, 128: 4, 256: 5, 288: 7}
BIT = .2


def bits(value, n):
    return [value >> (n - 1 - k) & 1 for k in range(n)]


def frame(size, channel, cts, payload):
    header = SIZES[size] << 5 | channel << 1 | cts
    return header, bits(SYNC, 16) + bits(header, 8) + [b for x in payload for b in bits(x, 8)]


def lane(n):
    return host.LANE + 0x80 * n


def random_frame(r, size):
    return frame(size, r.randrange(4, 8), r.randrange(2), r.randbytes(size // 8))


@cocotb.test()
async def cross_lfast_send(dut):
    """One frame of every size: each bit at its time, the line low before and after."""
    await send(dut, 1)


@cocotb.test(expect_fail=True)      # FV-66
async def cross_lfast_send_two(dut):
    """Two frames queued at once: "at least one bit 0" between them."""
    await send(dut, 2)


async def send(dut, queued):
    b, r = Bench(dut, await reset(dut)), rng('send')
    prog = await b.load(0, 'lfast/lfast_tx.cham', 1 / 15)
    await b.spi.write(lane(0) + host.L_DIV, [12 << 8])
    await b.spi.write(host.xbar_out_addr(0), [host.route(32)])
    await b.start(0)
    await b.wait(4)
    start = b.us()
    sent = [frame(8, 0, 0, [0])[1], frame(32, 0, 1, [255] * 4)[1]] + [random_frame(r, s)[1] for s in SIZES]
    room = 40
    for k in range(0, len(sent), queued):
        first, words = 0, []
        for line in sent[k:k + queued]:
            part = host.line_order_words(line)
            at = first
            first += len(part)
            words.append(len(part) - 1 | at << 8)
            assert first <= room
            await b.spi.write(prog.labels['frame'] + at, part)
        await b.put(0, words)
        await b.wait(sum(map(len, sent[k:k + queued])) * BIT + 40)
    edges = b.edges(out(0), start)
    assert edges[0][1] == 0 and edges[-1][1] == 0, 'the line rests high'
    samples, k = [], 1
    for n, line in enumerate(sent):
        assert k < len(edges) and edges[k][1] == 1, 'frame %d is missing' % n
        begin = edges[k][0]
        if n:
            assert begin - end > BIT * .95, 'no 0 before frame %d' % n
        got = []
        for i in range(len(line)):
            t = begin + (i + .5) * BIT
            while k + 1 < len(edges) and edges[k + 1][0] <= t:
                k += 1
            got.append(edges[k][1])
        assert got == line, (n, got, line)
        end = begin + len(line) * BIT
        for t, _ in edges:                  # each edge at a bit boundary
            if begin <= t < end:
                assert abs((t - begin) / BIT - round((t - begin) / BIT)) < .12, t - begin
        k += 1
        while k < len(edges) and not edges[k][1]:
            k += 1
        samples += got
    assert k == len(edges), 'more than the frames'


async def listener(dut):
    b = Bench(dut, await reset(dut))
    b.drive(ui(0), 0)
    prog = await b.load(1, 'lfast/lfast_rx.cham', 1 / 15, base=0x200)
    await b.spi.write(lane(1) + host.L_DIV, [12 << 8])
    await b.spi.write(lane(1) + host.L_CTRL, [host.lane_ctrl(idle_bits=20), host.lane_sync(SYNC, 16)])
    await b.spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=0)])
    await b.spi.write(prog.labels['ring'], [0] * 129)       # the memory model starts without values
    await b.start(1)
    await b.wait(6)
    return b, prog.labels['ring']


async def drive(b, line, bit=BIT):
    start = b.us()
    for k, level in enumerate(line):
        b.drive(ui(0), level)
        await b.wait(start + (k + 1) * bit - b.us())


async def receive(dut, gap, cases, bit=lambda n: BIT):
    """Send the frames `gap` bits apart, in pairs, and compare what the host gets."""
    b, ring = await listener(dut)
    r, at = rng('receive%d' % gap), 0
    for n in range(0, len(cases), 2):
        pair = [case if isinstance(case, tuple) else random_frame(r, case) for case in cases[n:n + 2]]
        for header, line in pair:
            await drive(b, line + [0] * gap, bit(n))
        b.drive(ui(0), 0)
        for header, line in pair:
            word = (await b.get(1, 1, 100))[0]
            assert word & 0x1FF == header, (n, hex(word), hex(header))
            payload = line[24:]
            data = []
            for _ in range(len(payload) // 8):
                data += await b.spi.read(ring + at)
                at = (at + 1) % 128
            assert word >> 16 == at or word >> 16 == at % 128, (word >> 16, at)
            assert [bits(x & 255, 8) for x in data] == [payload[k:k + 8] for k in range(0, len(payload), 8)], n
        await b.wait(8)


ZEROS = frame(288, 4, 0, bytes(36))
FAKE = frame(96, 5, 1, bytes([0xA8, 0x4B, 0x20] * 4))       # sync patterns in the payload


@cocotb.test()
async def cross_lfast_receive(dut):
    """All sizes, a payload without an edge, sync patterns in a payload, 10 bits
    between two frames, a sender that is 0.1 % off."""
    await receive(dut, 10, [*SIZES, ZEROS, FAKE, 8, 288, 32], lambda n: BIT * [1, 1.001, .999][n // 2 % 3])


@cocotb.test(expect_fail=True)      # FV-67
async def cross_lfast_receive_close(dut):
    """The shortest space between two frames: one 0."""
    await receive(dut, 1, [32, 64, FAKE, 96, 8, 32, 128, 8])


@cocotb.test()
async def cross_lfast_receive_sleep(dut):
    """A 1 after the last bit is the sleep bit, and the 8 bits of 0 that end sleep
    mode come before the next frame."""
    b, _ = await listener(dut)
    r = rng('sleep')
    for size, asleep in (32, 1), (32, 0), (8, 1), (8, 0):
        header, line = random_frame(r, size)
        await drive(b, line + [asleep] + [0] * 12)
        word = (await b.get(1, 1, 100))[0]
        assert word & 0x1FF == header | asleep << 8, (hex(word), hex(header), asleep)
