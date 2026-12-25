"""AT commands of the Panasonic PAN1321 Bluetooth module through the chip
pins (public draw #10): uart_tx and uart_rx, first as the host and then as
the module.
Both roles use UartLink: the programs uart_tx and uart_rx."""

import cocotb

from test import reset
from draw_bench import DrawBench, uart_options, rng, stack, named, refused
from draw_uart_text import both_ways, PINS

SIGROK_ID = 'pan1321'
BAUD = 250_000


def check(samples, want, chip_is_host):
    host_pin = 0 if chip_is_host else 1
    ann = stack([('uart', uart_options(BAUD)), (SIGROK_ID, {})], samples, 4e6,
                {'tx': host_pin, 'rx': 1 - host_pin})
    got = [t for _, t in named(SIGROK_ID, ann, 'text-verbose', 'warning')]
    assert got == want, (got, want)


def exchange(r, part):
    """Lines on the wire, and what they mean."""
    pin = ''.join(r.choice('0123456789') for _ in range(4))
    name = ''.join(r.choice('abcdefghijklmnopqrstuvwxyz') for _ in range(6))
    data = bytes(r.choice(b'0123456789ABCDEF') for _ in range(5))
    error = r.randrange(10, 99)
    parts = [
        [('AT+JRES', 'ROK', 'Triggering a software reset', 'Device initialized correctly'),
         ('AT+JSEC=3,1,2,04,' + pin, 'OK', 'Host set the Bluetooth PIN to "%s"' % pin,
          'Device acknowledged last command'),
         ('AT+JSLN=06,' + name, 'OK', 'Host set the Bluetooth name to "%s"' % name,
          'Device acknowledged last command')],
        [('AT+JAAC=1', 'OK', 'Auto-accept new connections', 'Device acknowledged last command'),
         ('AT+JSDA=%d,%s' % (len(data), data.decode()), 'OK',
          'Sending %d data bytes: %s' % (len(data), data.hex(' ')),
          'Device acknowledged last command'),
         ('AT+JPRO=0', 'ERR=%d' % error, 'Leaving production mode',
          'Device sent error code %d' % error)]][part]
    lines = [((a + '\r\n').encode(), (c + '\r\n').encode()) for a, c, _, _ in parts]
    return lines, [t for p in parts for t in p[2:]]


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_pan1321_host(dut):
    b = DrawBench(dut, await reset(dut))
    lines, want = exchange(rng('host'), 0)
    await both_ways(b, BAUD, lines, True)
    check(b.samples(PINS, 4e6), want, True)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_pan1321_module_and_negative(dut):
    """The chip answers, with a data transfer and an error code. Then the
    negative controls."""
    b = DrawBench(dut, await reset(dut))
    lines, want = exchange(rng('module'), 1)
    await both_ways(b, BAUD, lines, False)
    samples = b.samples(PINS, 4e6)
    check(samples, want, False)
    dut._log.info(refused(check, samples, want[:2] + [want[2][:-1] + '9'] + want[3:], False))
    fall = [t for t, v in b.edges(PINS[1]) if not v][1]
    dut._log.info(refused(check, b.samples(PINS, 4e6, flip=[(PINS[1], fall + 40 + 8, fall + 40 + 12)]),
                          want, False))
