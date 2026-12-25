"""FlexRay static frames through the chip pins (public draw #38) at 10 Mbit/s:
sent by lane 0 and received by lane 1."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import DrawBench, bits, number, out, ui, rng, stack, named, refused

SIGROK_ID = 'flexray'
RATE = 120e6
TXD, RXD = out(0), ui(0)
BIT = 0.1                                      # us
FRAME_INIT = {'A': 0xFEDCBA, 'B': 0xABCDEF}


def crc(data, width, poly, start):
    reg, top = start, 1 << width - 1
    for v in data:
        reg = (reg << 1 ^ (poly if bool(reg & top) ^ v else 0)) & (2 * top - 1)
    return reg


def frame(ident, cycle, payload, sync=0, startup=0, channel='A', tss=8):
    """TSS, FSS, then BSS and 8 bits for each byte, and FES."""
    head = bits(sync, 1) + bits(startup, 1) + bits(ident, 11) + bits(len(payload) // 2, 7)
    body = [0, 0, 1] + head + bits(crc(head, 11, 0x385, 0x01A), 11) + bits(cycle, 6)
    for v in payload:
        body += bits(v, 8)
    body += bits(crc(body, 24, 0x5D6DCB, FRAME_INIT[channel]), 24)
    line = [0] * tss + [1]
    for k in range(0, len(body), 8):
        line += [1, 0] + body[k:k + 8]
    return line + [0, 1]


def frames(r):
    first = [r.randrange(256) for _ in range(2 * r.randrange(2, 7))]
    return [dict(ident=r.randrange(1, 2048), cycle=r.randrange(64), payload=first, sync=1,
                 startup=1),
            dict(ident=r.randrange(1, 2048), cycle=r.randrange(64),
                 payload=[r.randrange(256) for _ in range(8)])]


def check(samples, want, channel='A'):
    got = [t for n, t in named(SIGROK_ID, stack([(SIGROK_ID, {'channel_type': channel})], samples,
                                                RATE, {'channel': 0}))
           if n in ('sync-frame', 'startup-frame', 'id', 'length', 'cycle', 'data-byte',
                    'header-crc', 'frame-crc', 'warning')]
    lines = []
    for f in want:
        lines += ['Sync frame indicator: %d' % f.get('sync', 0),
                  'Startup frame indicator: %d' % f.get('startup', 0), 'Frame ID: %d' % f['ident'],
                  'Payload length: %d' % (len(f['payload']) // 2), 'OK', 'Cycle: %d' % f['cycle']]
        lines += ['Data byte %d: 0x%02x' % kv for kv in enumerate(f['payload'])] + ['OK']
    got = ['OK' if 'CRC' in t and t.endswith('(OK)') else t for t in got]
    assert got == lines, (got, lines)


async def lane(b, number_, sync):
    # IDLE_BITS 0: every edge sets the bit clock. The edge window is one clock at 6 per bit.
    for offset, word in ((host.L_DIV, 6 << 8), (host.L_CTRL, host.lane_ctrl(idle_bits=0)),
                         (host.L_SYNC, sync)):
        await b.spi.write(host.lane_addr(number_, offset), [word])


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_flexray_send_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('send')
    want, channel = frames(r), r.choice('AB')
    prog = await b.load(1, 'lfast/lfast_tx.cham', 1 / 15)
    await b.spi.write(host.xbar_out_addr(TXD), [host.route(host.src_lane(0), invert=True)])
    await lane(b, 0, 0)
    line = []
    for f in want:                             # 20 bits of pause after each frame
        line += frame(channel=channel, **f) + [1] * 20
    line += [1] * (-len(line) % 32)
    # lfast_tx is low when idle, and the pin inverts it: so are the bits.
    words = [sum((1 - v) << k for k, v in enumerate(line[n:n + 32]))
             for n in range(0, len(line), 32)]
    await b.spi.write(prog.labels['frame'], words)
    await b.start(1)
    await b.wait(5)
    b.begin = b.us()
    await b.put(1, [len(words) - 1])
    await b.wait(len(line) * BIT + 10)
    samples = b.samples((TXD,), RATE)
    check(samples, want, channel)
    dut._log.info(refused(check, samples, want, 'AB'[channel == 'A']))
    edges = [t for t, _ in b.edges(TXD, b.begin)[1:]]
    assert all(abs((t - edges[0]) / BIT - round((t - edges[0]) / BIT)) < 0.1 for t in edges)
    at = edges[0] + (8 + 1 + 10 * 5 + 4) * BIT  # in the first data byte
    dut._log.info(refused(check, b.samples((TXD,), RATE, flip=[(TXD, at, at + BIT)]), want,
                          channel))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_flexray_receive(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('receive')
    b.drive(RXD, 1)
    prog = await b.load(2, 'spdif/spdif_rx.cham', 1 / 15)
    await b.spi.write(prog.labels['ring'], [0] * 40)
    await b.spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])
    await lane(b, 1, host.lane_sync(0b000110, 6))
    await b.start(2)
    await b.wait(3)
    b.begin = b.us()
    want = frames(r)
    for f in want:
        line = frame(**f)
        # From the first bit after "FSS, BSS" to FES. The length is known:
        # every slot of the static segment has one.
        content = line[8 + 3:]
        count = -(-len(content) // 32)
        await b.put(2, [count - 1])
        await b.wait(3)
        for level in line:
            b.drive(RXD, level)
            await b.wait(BIT)
        await b.wait(40 * BIT)
        await b.get(2, 1)
        words = await b.spi.read(prog.labels['ring'], count)
        got = [w >> k & 1 for w in words for k in range(32)][:len(content)]
        assert got == content, (got, content)
        body = [v for k in range(0, len(got) - 2, 10) for v in got[k:k + 8]]
        assert number(body[-24:]) == crc(body[:-24], 24, 0x5D6DCB, FRAME_INIT['A'])
        assert number(body[23:34]) == crc(body[3:23], 11, 0x385, 0x01A)
    check(b.samples((RXD,), RATE), want)
