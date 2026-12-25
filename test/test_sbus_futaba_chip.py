"""Futaba SBUS through the chip pins (public draw #20): 25 bytes of 8E2 at
100 kbaud on an inverted line, sent and received by the chip."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import (DrawBench, UART_TX, UART_RX, uart_sender, uart_options, rng, stack, named,
                        refused)

SIGROK_ID = 'sbus_futaba'
RATE = 8e6
SCALE = 2                                      # 200 kbaud instead of 100
BAUD = 100_000 * SCALE


def message(channels, digital, lost, failsafe):
    value = sum(v << 11 * k for k, v in enumerate(channels))
    flags = digital[0] | digital[1] << 1 | lost << 2 | failsafe << 3
    return [0x0F] + list(value.to_bytes(22, 'little')) + [flags, 0x00]


def check(samples, messages):
    opts = uart_options(BAUD, parity='even', stop_bits=2.0, invert_rx='yes')
    ann = stack([('uart', opts), (SIGROK_ID, {'prop_val_min': 0, 'prop_val_max': 2047})], samples,
                RATE, {'rx': 0})
    got, want = named(SIGROK_ID, ann), []
    for channels, digital, lost, failsafe in messages:
        want += [('header', '0x0f')] + [('proportional', str(v)) for v in channels]
        want += [('digital', str(v)) for v in digital]
        want += [('framelost', str(lost)), ('failsafe', str(failsafe)), ('footer', '0x00')]
    assert got == want, (got, want)


def messages(r, count=2):
    return [([r.randrange(2048) for _ in range(16)], (r.randrange(2), r.randrange(2)),
             r.randrange(2), r.randrange(2)) for _ in range(count)]


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_sbus_transmitter_and_negative(dut):
    b, sent = DrawBench(dut, await reset(dut)), messages(rng('send'), 1)
    await b.load(1, 'sbus_futaba/sbus_tx.cham', 5 / SCALE, outs=(UART_TX,))
    await b.spi.write(host.xbar_out_addr(UART_TX), [host.route(host.src_engine(1, 0),
                                                                invert=True)])
    await b.start(1)
    await b.wait(100)
    b.begin = b.us()
    for m in sent:
        await b.put(1, [v << 1 | v.bit_count() % 2 << 9 | 3 << 10 for v in message(*m)])
        await b.wait(50e6 / BAUD)                       # an idle line separates messages
    samples = b.samples((UART_TX,), RATE)
    check(samples, sent)
    wrong = [([sent[0][0][0] ^ 1] + sent[0][0][1:],) + sent[0][1:]]
    dut._log.info(refused(check, samples, wrong))
    first = b.edges(UART_TX, b.begin)[0][0]
    at = first + 1e6 / BAUD * (12 * 5 + 3)
    dut._log.info(refused(check, b.samples((UART_TX,), RATE,
                                           flip=[(UART_TX, at, at + 1e6 / BAUD)]), sent))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_sbus_receiver(dut):
    b, sent = DrawBench(dut, await reset(dut)), messages(rng('receive'), 1)
    b.drive(UART_RX, 0)
    await b.load(1, 'sbus_futaba/sbus_rx.cham', 1.25 / SCALE, ins=(UART_RX,), autopush=True)
    await b.start(1)
    await b.wait(100)
    b.begin = b.us()
    await b.wait(10)                           # the decoder needs an idle line first

    class Inverted:
        wait = staticmethod(b.wait)

        @staticmethod
        def drive(pin, level):
            b.drive(pin, 1 - level)
    for m in sent:
        want = message(*m)
        reader = cocotb.start_soon(b.get(1, 25))
        await uart_sender(Inverted, UART_RX, BAUD, want, parity='even', stop=2)
        got = [w ^ 0x1FF for w in await reader]
        assert [w & 0xFF for w in got] == want
        assert all(w >> 9 == 0 and (w & 0x1FF).bit_count() % 2 == 0 for w in got)
        await b.wait(160)
    check(b.samples((UART_RX,), RATE), sent)
