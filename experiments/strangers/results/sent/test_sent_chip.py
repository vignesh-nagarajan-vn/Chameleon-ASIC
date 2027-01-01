"""SENT (SAE J2716) receiver through the chip pins: the wire is ui[0].

The sensor and the CRC are written from the description in
experiments/strangers/pool.md, and sigrok has no decoder for SENT. The sensor
keeps its own time in picoseconds, so its edges are not on the chip's clock.

SENT_RECORD=1 writes the wire and the frames of chip_sent into
programs/sent/edges.txt and values.txt."""
import os
import random

import cocotb
from cocotb.triggers import ClockCycles, Timer
from cocotb.utils import get_sim_time

from test import reset, ROOT, CLOCK_HZ
from chameleon import asm, host

FOLDER = os.path.join(ROOT, 'programs', 'sent')
ENGINE = 0                          # its input 0 reads ui[0] after reset
DIV = 0x100                         # one tick is 1/15 us
US = CLOCK_HZ / 1e6                 # clocks per us
RX_OVERFLOW = 1 << 26               # STATUS, architecture.md section 3.1


def crc(data):
    """x^4+x^3+x^2+1, start value 5: shift in 6 nibbles, then 4 zero bits."""
    reg = 5
    for nibble in list(data) + [0]:
        for k in (3, 2, 1, 0):
            reg = reg << 1 | nibble >> k & 1
            if reg & 0x10:
                reg ^= 0b11101
    return reg


def frame(status, *data):
    assert len(data) == 6
    return [status, *data, crc(data)]


def nibbles(word):
    return [word >> k & 15 for k in range(28, -1, -4)]


class Sensor:
    """A SENT sensor. Every pulse is a falling edge, 5 ticks low, then high."""

    def __init__(self, spi):
        self.spi = spi
        self.edges = []
        self.level(1)

    def level(self, v):
        self.spi._pin(0, v)
        self.edges.append((round(get_sim_time('ns')), v))

    async def pulse(self, ticks, tick_us):
        low = round(5 * tick_us * 1e6)
        self.level(0)
        await Timer(low, 'ps')
        self.level(1)
        await Timer(round(ticks * tick_us * 1e6) - low, 'ps')

    async def frame(self, values, tick_us):
        await self.pulse(56, tick_us)
        for n in values:
            await self.pulse(12 + n, tick_us)

    async def rest(self, us, tick_us=3):
        """The falling edge that ends the last nibble, then no more edges."""
        await self.pulse(5 + us / tick_us, tick_us)


async def start(dut, fault=None):
    """Load and start the program. fault = (text, other text) changes it."""
    spi = await reset(dut)
    sensor = Sensor(spi)
    with open(os.path.join(FOLDER, 'sent.cham')) as f:
        source = f.read()
    if fault:
        assert source.count(fault[0]) == 1, fault
        source = source.replace(*fault)
    prog = asm.assemble(source)[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(ENGINE, host.CFG0),
                    host.cfg_words(prog.config(), DIV, in_right=False))
    await spi.write(host.engine_addr(ENGINE, host.CONTROL), [host.CTRL_START])
    return spi, sensor


async def take(spi, received):
    """Read all frames that wait in the RX FIFO."""
    while (await spi.read(host.engine_addr(ENGINE, host.FIFO_STATUS)))[0] >> 2 & 3:
        word = (await spi.read(host.engine_addr(ENGINE, host.RX_FIFO)))[0]
        received.append(nibbles(word))


async def listen(dut, spi, received):
    while True:
        await take(spi, received)
        await ClockCycles(dut.clk, round(100 * US))


def check(received, sent):
    assert received == sent, f'the host got {received}, the sensor sent {sent}'
    for values in received:
        assert crc(values[1:7]) == values[7], f'CRC of {values}'


async def run(dut, todo, fault=None):
    """todo: (tick in us, frame, rest after it in us or None). Without a rest
    the next calibration pulse follows at once."""
    spi, sensor = await start(dut, fault)
    received = []
    listener = cocotb.start_soon(listen(dut, spi, received))
    await Timer(50, 'us')
    for tick_us, values, rest in todo:
        await sensor.frame(values, tick_us)
        if rest:
            await sensor.rest(rest, tick_us)
    await Timer(150, 'us')          # the host has looked once more
    listener.cancel()
    sent = [values for _, values, _ in todo]
    check(received, sent)
    return sensor, sent


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_sent(dut):
    """Ticks of 3, 2.7 and 3.3 us, every nibble value, frames without a gap,
    and a rest of 160 us that is as long as a calibration pulse."""
    sensor, sent = await run(dut, [
        (3.0, frame(0, 1, 2, 3, 4, 5, 6), None),
        (3.0, frame(7, 8, 9, 10, 11, 12, 13), 160),
        (2.7, frame(14, 15, 0, 15, 0, 14, 1), None),
        (3.3, frame(15, 15, 0, 15, 0, 14, 1), 30),
        (random.uniform(2.7, 3.3), frame(*(random.randrange(16) for _ in range(7))), 30),
    ])
    if os.environ.get('SENT_RECORD'):
        with open(os.path.join(FOLDER, 'edges.txt'), 'w') as f:
            f.write('# sent: wire\n')
            f.writelines(f'{ns} {level}\n' for ns, level in sensor.edges)
        with open(os.path.join(FOLDER, 'values.txt'), 'w') as f:
            f.writelines(' '.join(map(str, values)) + '\n' for values in sent)


@cocotb.test(timeout_time=10, timeout_unit='ms')
async def chip_sent_around(dut):
    """What is not a whole frame gives no word, and the next frame arrives:
    the end of a frame, a frame that breaks off, nibbles of 11 and 28 ticks.
    Then a host that does not read: two frames stay, the third is lost."""
    spi, sensor = await start(dut)
    received = []
    good = [frame(k, 3 * k, 15, 0, k, 9, 1) for k in range(1, 5)]
    for n in (4, 0, 15):                        # the program starts in a frame
        await sensor.pulse(12 + n, 3)
    await sensor.frame(good[0], 3)
    await sensor.frame([1, 2, 3, 4, 5, 6, 7], 3)    # breaks off, the line rests
    await sensor.rest(1092.27 - 15 + 45, 3)     # a nibble of 3, modulo 16 bits
    await sensor.frame([1, 2, 3, 4, 5, 6, 7, -1], 3)
    await sensor.frame([1, 2, 3, 4, 5, 6, 16, 7], 3)
    await sensor.frame([1, 2, 3], 3)            # the next frame cuts it off
    await sensor.frame(good[1], 3)
    await sensor.frame(good[2], 3)              # the FIFO is full
    await sensor.rest(30, 3)
    status = host.engine_addr(ENGINE, host.DEBUG0) + 5
    assert (await spi.read(status))[0] & RX_OVERFLOW, 'the host sees no lost frame'
    await take(spi, received)
    await sensor.frame(good[3], 3)
    await sensor.rest(30, 3)
    await take(spi, received)
    check(received, [good[0], good[1], good[3]])


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_sent_negative(dut):
    """The check must notice a program that does not measure the tick but
    takes it as 3 us. The first frame has such a tick."""
    todo = [(3.0, frame(3, 1, 4, 1, 5, 9, 2), None), (2.7, frame(6, 5, 3, 5, 8, 9, 7), 30)]
    try:
        await run(dut, todo, fault=('shr x, 3  ', 'set x, 1260'))
    except AssertionError as error:
        dut._log.info('the check failed, as it should: %s', error)
        assert f'the host got [{todo[0][1]}' in str(error), 'the first frame is wrong too'
    else:
        raise RuntimeError('the check passed a wrong program')
