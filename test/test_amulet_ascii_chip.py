"""Amulet ASCII messages through the chip pins (public draw #1): uart_tx on
uo_out[0] and uart_rx on ui_in[0]. The chip is the host processor and then
the display. A message is a command byte, two hex digits of address and the
value in hex digits, or a string that ends with 0."""

import cocotb

from test import reset
from draw_bench import (DrawBench, UartLink, UART_TX, UART_RX, uart_sender, uart_options, rng,
                        stack, named, refused)

SIGROK_ID = 'amulet_ascii'
BAUD = 250_000
SBV, SWV, SSV = 0xD5, 0xD6, 0xD7            # the reply is the command + 0x10
NAMES = {SBV: 'sbv', SWV: 'swv', SSV: 'ssv'}


def message(command, address, value, reply=False):
    head = [command + 0x10 * reply] + list(b'%02X' % address)
    if command == SSV:
        return head + list(value) + [0]
    return head + list(b'%0*X' % (2 if command == SBV else 4, value))


def random_messages(r):
    return [(SBV, r.randrange(256), r.randrange(256)),
            (SWV, r.randrange(256), r.randrange(1 << 16)),
            (SSV, r.randrange(256), bytes(r.randrange(0x20, 0x7F) for _ in range(5)))]


def expected(messages):
    """What sigrok has to say about commands and echoes. Its reading of a word
    echo is wrong for the digits A to F (it subtracts 0x30), so there only the
    address is compared here, and the bytes in the test itself."""
    out = []
    for command, address, value in messages:
        text = {SBV: lambda: '0x%02X' % value, SWV: lambda: '0x%04x' % value,
                SSV: lambda: value.decode()}[command]()
        for tail in ('', 'r'):
            out += [('field', 'Address: 0x%02X' % address)]
            if (command, tail) != (SWV, 'r'):
                out += [('field', 'Value: ' + text)]
            out += [(NAMES[command] + tail, '')]
    return out


def check(samples, messages):
    try:
        ann = stack([('uart', uart_options(BAUD)), (SIGROK_ID, {})], samples, 4e6,
                    {'tx': 0, 'rx': 1})
    except ValueError as error:                # the decoder stops at a character that is no digit
        raise AssertionError(str(error)) from None
    got, word_echo = [], False
    assert not named(SIGROK_ID, ann, 'warning'), named(SIGROK_ID, ann, 'warning')
    for kind, text in named(SIGROK_ID, ann):
        if kind == 'field' and text.startswith('Command'):
            word_echo = '(SWVR)' in text
        elif kind == 'field':
            if not (word_echo and text.startswith('Value')):
                got.append((kind, text))
        elif kind != 'bit':
            got.append((kind, ''))
    assert got == expected(messages), got


async def exchange(dut, messages, chip_is_host, spoil=0):
    """Each command and its echo. Returns the bench and what the chip read."""
    b = DrawBench(dut, await reset(dut))
    link, heard = await UartLink(b).open(BAUD), []
    for m in messages:
        command, echo = message(*m), message(*m, reply=True)
        echo[-1] ^= spoil
        rx = link.receive(len(command))
        if chip_is_host:
            await link.send(command)
            await uart_sender(b, UART_RX, BAUD, echo)
        else:
            await uart_sender(b, UART_RX, BAUD, command)
            assert await rx == command
            await link.send(echo)
        heard.append(await rx)
    await b.wait(20)
    return b, heard


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_amulet_host(dut):
    """The chip sets a byte, a word and a string, and reads the echoes."""
    messages = random_messages(rng('amulet host'))
    b, heard = await exchange(dut, messages, True)
    assert heard == [message(*m, reply=True) for m in messages], heard
    check(b.samples([UART_TX, UART_RX], 4e6), messages)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_amulet_display(dut):
    """The chip is the display: it takes the commands and echoes them."""
    messages = random_messages(rng('amulet display'))
    b, _ = await exchange(dut, messages, False)
    check(b.samples([UART_TX, UART_RX], 4e6), messages)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_amulet_negative(dut):
    """A wrong digit in the echo and a flipped bit on the wire are seen."""
    messages = random_messages(rng('amulet negative'))[:1]
    b, heard = await exchange(dut, messages, True, spoil=1)
    assert heard != [message(*m, reply=True) for m in messages]
    pins = [UART_TX, UART_RX]
    dut._log.info(refused(check, b.samples(pins, 4e6), messages))
    b, _ = await exchange(dut, messages, True)
    check(b.samples(pins, 4e6), messages)
    start = next(t for t, level in b.edges(UART_TX) if not level)
    bit = 1e6 / BAUD                       # bit 0 of the second address digit
    span = (UART_TX, start + 21 * bit, start + 22 * bit)
    dut._log.info(refused(check, b.samples(pins, 4e6, flip=[span]), messages))
