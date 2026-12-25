"""MIDI through the chip pins (public draw #68): messages both ways on the
UART programs, at 31250 baud and eight times faster."""

import re

import cocotb

from test import reset
from draw_bench import (DrawBench, UartLink, UART_TX, UART_RX, uart_sender, rng, stack, named,
                        refused)

SIGROK_ID = 'midi'
MIDI = 31250
CLOCK, SENSING = 0xF8, 0xFE


def performance(r):
    """(bytes, lines): notes with running status, a clock inside a message, a
    bend, a pressure and a system exclusive message."""
    channel, note, speed = r.randrange(16), r.randrange(24, 100), r.randrange(1, 128)
    low, high, press = (r.randrange(128) for _ in range(3))
    body = [r.randrange(128) for _ in range(3)]
    name = 'Channel %d: ' % (channel + 1)
    data = [0x90 | channel, note, speed, note + 4, CLOCK, speed, note, 0,   # running status
            0xE0 | channel, low, high, 0xD0 | channel, press,
            0xF0, 0x7D] + body + [0xF7, SENSING]
    return data, [
        name + 'note on (note = %d, velocity = %d)' % (note, speed),
        'System Realtime: timing clock',
        name + 'note on (note = %d, velocity = %d)' % (note + 4, speed),
        name + 'note off (note = %d, velocity = 0)' % note,
        name + 'pitch bend change 0x%02x 0x%02x (%d)' % (low, high, high << 7 | low),
        name + 'channel pressure / aftertouch %d' % press,
        'system exclusive: for with payload ' + ''.join('0x%02x ' % v for v in body),
        'System Realtime: active sensing']


def check(samples, rate, baud, want):
    ann = stack([('uart', {'baudrate': baud}), (SIGROK_ID, {})], samples, rate, {'rx': 0})
    # The names of notes and makers are the decoder's: compare without them.
    got = [re.sub(" '[^']*'", '', t) for _, t in named(SIGROK_ID, ann)]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_midi_out_and_negative(dut):
    """One message at the real rate."""
    b, r = DrawBench(dut, await reset(dut)), rng('out')
    link = await UartLink(b).open(MIDI)
    channel, note, speed = r.randrange(16), r.randrange(128), r.randrange(1, 128)
    await link.send([0x90 | channel, note, speed])
    want = ['Channel %d: note on (note = %d, velocity = %d)' % (channel + 1, note, speed)]
    samples = b.samples((UART_TX,), 16 * MIDI)
    check(samples, 16 * MIDI, MIDI, want)
    dut._log.info(refused(check, samples, 16 * MIDI, MIDI, [want[0].replace(' on', ' off')]))
    at = next(t for t, v in b.edges(UART_TX)[1:] if not v) + 32 * 12     # bit 1 of the note
    dut._log.info(refused(check, b.samples((UART_TX,), 16 * MIDI,
                                           flip=[(UART_TX, at, at + 32)]), 16 * MIDI, MIDI, want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_midi_messages(dut):
    """All messages both ways, eight times faster to keep the simulation short."""
    b, r = DrawBench(dut, await reset(dut)), rng('messages')
    baud = 8 * MIDI
    link = await UartLink(b).open(baud)
    data, want = performance(r)
    begin = b.us()
    await link.send(data)
    check(b.samples((UART_TX,), 16 * baud, start=begin), 16 * baud, baud, want)
    data, want = performance(r)
    begin, reader = b.us(), link.receive(len(data))
    await b.wait(10 * link.bit)
    await uart_sender(b, UART_RX, baud, data)
    assert await reader == data
    await b.wait(20 * link.bit)
    check(b.samples((UART_RX,), 16 * baud, start=begin), 16 * baud, baud, want)
