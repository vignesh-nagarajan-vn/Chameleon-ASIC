"""The frames of the ARM trace port through the chip pins (public draw #34):
three streams on UART (SWO), sent by the chip as the target and received by it
as the probe. UartLink runs uart_tx and uart_rx."""

import cocotb

from test import reset
from draw_bench import DrawBench, UART_RX, rng, stack, named, refused, uart_options
from draw_trace import BAUD, RATE, formatter, sent, received

SIGROK_ID = 'arm_tpiu'
SYNC = [0xFF, 0xFF, 0xFF, 0x7F]


# The example in the CoreSight Architecture Specification (IHI 0029E), D4.2.
assert formatter([(3, 0xAA), (3, 0xA6), (3, 0xA7), (3, 0xA8), (0x15, 0x55), (0x15, 0x52),
                  (0x15, 0x53), (0x15, 0x54), (3, 0xCA), (3, 0xC6), (3, 0xC7), (3, 0xC8)]) == [
    list(bytes.fromhex('07AAA6A72BA854525254 07CAC6C7C81C'))]


def check(samples, items):
    for stream in {s for s, _ in items}:
        ann = named(SIGROK_ID, stack([('uart', uart_options(BAUD)),
                                      (SIGROK_ID, {'stream': stream})], samples, RATE, {'rx': 0}))
        got = [t for n, t in ann if n == 'data']
        want = ['0x%02x' % v for s, v in items if s == stream]
        assert got == want, (stream, got, want)
    order = [s for k, (s, _) in enumerate(items) if not k or items[k - 1][0] != s]
    names = [t for n, t in ann if n == 'stream']
    # The last stream is shown only if padding follows it.
    assert names + ['Stream %d' % order[-1]] * (len(names) < len(order)) == [
        'Stream %d' % s for s in order], names


def trace(r):
    items = []
    for stream in (1, 2, 1, 5, 2):
        items += [(stream, r.randrange(256)) for _ in range(r.randrange(1, 6))]
    return items, SYNC + [v for f in formatter(items) for v in f]


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_arm_tpiu_target_and_negative(dut):
    b, (items, data) = DrawBench(dut, await reset(dut)), trace(rng('target'))
    samples = await sent(b, data)
    check(samples, items)
    dut._log.info(refused(check, samples, items[:-1] + [(items[-1][0], items[-1][1] ^ 1)]))


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_arm_tpiu_probe_and_negative(dut):
    b, (items, data) = DrawBench(dut, await reset(dut)), trace(rng('probe'))
    check(await received(b, data), items)
    fall = [t for t, v in b.edges(UART_RX, b.begin) if not v][0]
    at = fall + (5 * 11 + 4) * 1e6 / BAUD         # bit 3 of the first data byte
    dut._log.info(refused(check, b.samples((UART_RX,), RATE, flip=[(UART_RX, at, at + 4)]), items))
