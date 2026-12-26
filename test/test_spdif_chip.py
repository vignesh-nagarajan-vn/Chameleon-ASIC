"""S/PDIF through the chip pins (public draw #32) at the full rate of 44.1
kHz: 5.6448 million half cells per second, sent and received by the chip."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import DrawBench, bits, out, ui, rng, stack, named, refused

SIGROK_ID = 'spdif'
RATE = 120e6
LINE_TX, LINE_RX = out(0), ui(0)
CELL = 1 / (44_100 * 128)                      # s, half a bit
PREAMBLE = {'B': '11101000', 'M': '11100010', 'W': '11100100'}


def subframe(kind, sample, validity, user, status):
    """Half cells of one subframe: preamble, 24 bits lowest first, V, U, C and
    even parity. Each bit starts with a change; a 1 has one in the middle."""
    data = bits(sample, 24)[::-1] + [validity, user, status]
    data.append(sum(data) % 2)
    cells, level = [int(c) for c in PREAMBLE[kind]], 0
    for v in data:
        level ^= 1
        cells.append(level)
        level ^= v
        cells.append(level)
    assert level == 0                          # so every preamble starts high
    return cells


def block(r, count):
    """The first `count` frames of a block, two subframes each."""
    result = []
    for k in range(count):
        for kind in ('M' if k else 'B', 'W'):
            result.append((kind, r.randrange(1 << 24), r.randrange(2), r.randrange(2),
                           r.randrange(2)))
    return result


def lead():
    """Two silent frames, for the decoder to find the three pulse widths."""
    return [('M', 1, 0, 0, 1), ('W', 1, 0, 0, 1)] * 2


def check(samples, frames):
    ann = named(SIGROK_ID, stack([(SIGROK_ID, {})], samples, RATE, {'data': 0}))
    got = [t for n, t in ann if n in ('preamble', 'sample', 'validity', 'subcode', 'chan_stat',
                                      'parity')]
    want = []
    for kind, sample, v, u, c in frames:
        want += ['Preamble ' + kind, 'Audio 0x%x' % sample, 'VE'[v], 'S: %d' % u, 'C: %d' % c,
                 'P: %d' % ((sample.bit_count() + v + u + c) % 2)]
    first = got.index('Preamble B') if 'Preamble B' in got else 0
    assert got[first:first + len(want)] == want, (got, want)


async def lane(b, number, sync):
    spi = b.spi
    for offset, word in ((host.L_DIV, round(CELL * 60e6 * 256)),
                         (host.L_CTRL, host.lane_ctrl(idle_bits=20)), (host.L_SYNC, sync)):
        await spi.write(host.lane_addr(number, offset), [word])


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_spdif_send_and_negative(dut):
    b, frames = DrawBench(dut, await reset(dut)), block(rng('send'), 6)
    prog = await b.load(1, 'lfast/lfast_tx.cham', 1 / 15)
    await b.spi.write(host.xbar_out_addr(LINE_TX), [host.route(host.src_lane(0))])
    await lane(b, 0, 0)
    cells = [v for f in lead() + frames for v in subframe(*f)] + [1] + [0] * 31
    words = [sum(v << k for k, v in enumerate(cells[n:n + 32])) for n in range(0, len(cells), 32)]
    await b.spi.write(prog.labels['frame'], words)
    await b.start(1)
    await b.wait(5)
    b.begin = b.us()
    await b.put(1, [len(words) - 1])
    await b.wait(len(cells) * CELL * 1e6 + 10)
    samples = b.samples((LINE_TX,), RATE)
    check(samples, frames)
    wrong = frames[:-1] + [frames[-1][:1] + (frames[-1][1] ^ 1,) + frames[-1][2:]]
    dut._log.info(refused(check, samples, wrong))
    edges = [t for t, _ in b.edges(LINE_TX, b.begin)[1:]]
    at = edges[0] + (len(cells) - 32 - 40) * CELL * 1e6
    dut._log.info(refused(check, b.samples((LINE_TX,), RATE, flip=[(LINE_TX, at, at + 0.18)]),
                          frames))
    # The rate is right to 0.1 %, and no edge is more than 20 ns off.
    rate = (len(cells) - 32) / (edges[-2] - edges[0])
    assert abs(rate / 5.6448 - 1) < 1e-3, rate
    late = [abs((t - edges[0]) * rate - round((t - edges[0]) * rate)) / rate for t in edges]
    assert max(late) < 0.02, max(late)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_spdif_receive(dut):
    b, frames = DrawBench(dut, await reset(dut)), block(rng('receive'), 6)
    b.drive(LINE_RX, 0)
    prog = await b.load(2, 'spdif/spdif_rx.cham', 1 / 15)
    await b.spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])
    await lane(b, 1, host.lane_sync(0xE8, 8))
    cells = [v for f in frames for v in subframe(*f)]
    count = len(cells) // 32
    await b.spi.write(prog.labels['ring'], [0] * (count + 1))
    await b.start(2)
    await b.put(2, [count - 1])
    await b.wait(5)
    b.begin = b.us()
    sent = [v for f in lead() + frames + lead() for v in subframe(*f)]
    for level in sent:
        b.drive(LINE_RX, level)
        await b.wait(CELL * 1e6)
    await b.get(2, 1)
    words = await b.spi.read(prog.labels['ring'], count)
    got = [w >> k & 1 for w in words for k in range(32)]
    # The words start after the first preamble.
    assert got[:len(cells) - 8] == cells[8:]
    check(b.samples((LINE_RX,), RATE), frames)
