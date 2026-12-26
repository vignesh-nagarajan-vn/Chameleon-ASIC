"""LFAST through the chip pins (public draw #17), 5 Mbit/s mode: the chip
sends control and data frames, and receives those of a bench sender."""

import cocotb

from test import reset
from draw_bench import DrawBench, rng, stack, named, refused
from draw_lfast import LfastLink, LINE_TX, LINE_RX, RATE, frame, lfast_sender

SIGROK_ID = 'lfast'
CHANNELS = {0: 'Interface Control / PING', 2: 'Slave Interface Control / Read',
            4: 'Data Channel A', 7: 'Data Channel D'}
SIZES = {1: '8 bit', 4: '32 bit / 4 byte', 8: '64 bit / 8 byte', 12: '96 bit / 12 byte'}
CONTROL = {0x00: 'PING', 0x02: 'Slave interface clock multiplier start',
           0x31: 'Enable slave interface transmitter'}


def check(samples, frames):
    ann = stack([(SIGROK_ID, {})], samples, RATE, {'data': 0})
    got, want = [g for g in named(SIGROK_ID, ann) if g[0] != 'bit'], []
    for channel, payload, cts, sleep in frames:
        want += [('sync', 'Sync OK'), ('header_pl_size', SIZES[len(payload)]),
                 ('header_ch_type', CHANNELS[channel]), ('header_cts', str(cts))]
        if payload == [0]:                         # sigrok loses bytes in a long run without an edge
            continue
        want += [('payload' if 4 <= channel else 'ctrl_data',
                  '%02X' % v if channel >= 4 or k else CONTROL[v]) for k, v in enumerate(payload)]
        want.append(('sleep', 'LVDS sleep mode request' if sleep
                     else 'No LVDS sleep mode request'))
    assert got == want, (got, want)


def frames_of(r):
    return [(0, [0x02], 1, 0), (0, [0x00], 0, 0), (4, [r.randrange(1, 256) for _ in range(12)], 1, 0),
            (0, [0x31], 1, 0), (7, [r.randrange(1, 256) for _ in range(4)], 0, 1),
            (4, [0, 0xFF, 0xFF, 0, 0xFF, 0x55, 0, 0x80], 1, 0)]


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_lfast_send_and_negative(dut):
    b, frames = DrawBench(dut, await reset(dut)), frames_of(rng('send'))
    b.drive(LINE_RX, 0)
    link = await LfastLink(b).open()
    await link.send([frame(*f) for f in frames])
    samples = b.samples((LINE_TX,), RATE)
    check(samples, frames)
    edges = [t for t, _ in b.edges(LINE_TX)[1:]]
    assert all(abs((t - edges[0]) / 0.2 - round((t - edges[0]) / 0.2)) < 0.12 for t in edges)
    wrong = list(frames)
    wrong[2] = (4, frames[2][1][:-1] + [frames[2][1][-1] ^ 1], 1, 0)
    dut._log.info(refused(check, samples, wrong))
    at = edges[0] + 0.2 * (16 + 8 + 3)
    dut._log.info(refused(check, b.samples((LINE_TX,), RATE, flip=[(LINE_TX, at, at + 0.2)]),
                          frames))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_lfast_receive(dut):
    b, frames = DrawBench(dut, await reset(dut)), frames_of(rng('receive'))
    b.drive(LINE_RX, 0)
    link = await LfastLink(b).open()
    for f in frames:
        await lfast_sender(b, LINE_RX, frame(*f))
        header, payload, sleep = await link.receive()
        assert (header >> 1 & 15, payload, header & 1, sleep) == f, (hex(header), payload, f)
    check(b.samples((LINE_RX,), RATE), frames)
