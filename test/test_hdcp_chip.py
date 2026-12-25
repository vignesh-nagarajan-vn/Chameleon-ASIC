"""HDCP messages over the DDC bus through the chip pins (public draw #19):
the chip as source (i2c_transfer) and as sink (i2c_target). Only the messages
are here, with random numbers for keys. There is no authentication."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named, refused)
from draw_links import I2cTargetLink, i2c_controller

SIGROK_ID = 'hdcp'
RATE = 12e6
SINK = 0x3A


class Sink(I2cRegs):
    """The HDCP port. 0x60 and 0x80 are FIFOs: the offset does not count up."""

    def __init__(self, regs):
        super().__init__(SINK, regs)
        self.heard, self.answer = [], []

    def wrote(self, byte):
        if self.first or self.pointer != 0x60:
            return super().wrote(byte)
        self.heard.append(byte)
        return True

    def send(self):
        return self.answer.pop(0) if self.pointer == 0x80 else super().send()


def check(samples, want):
    ann = stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS)
    got = [t for _, t in named(SIGROK_ID, ann)]
    assert got == want, (got, want)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_hdcp_source_and_negative(dut):
    """HDCP 1.4: Bksv, An, Aksv and Bstatus. HDCP 2.2: version, AKE_Init,
    status and the certificate message (cut to 6 bytes)."""
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('source')
    regs = [r.randrange(256) for _ in range(256)]
    regs[0x40] = 0x90                                      # Bcaps: HDMI, 400 kHz allowed
    regs[0x41:0x43] = [0x00, 0x10]                         # Bstatus: HDMI mode, no repeater
    regs[0x50] = 0x04
    regs[0x70:0x72] = [6, 0]                               # RxStatus: 6 bytes are ready
    sink = Sink(regs)
    sink.answer = [3] + [r.randrange(256) for _ in range(5)]
    message = list(sink.answer)
    cocotb.start_soon(i2c_device(b, sink))
    link = await I2cLink(b).open(400)

    async def read(offset, count):
        got = await link.run(link.write(SINK, [offset], stop=False) + link.read(SINK, count))
        assert got[0][1] and got[1][1]
        return [v for v, _ in got[3:]]
    an, aksv = ([r.randrange(256) for _ in range(n)] for n in (8, 5))
    assert await read(0x00, 5) == regs[0x00:0x05]
    await link.run(link.write(SINK, [0x18] + an) + link.write(SINK, [0x10] + aksv))
    assert sink.regs[0x18:0x20] == an and sink.regs[0x10:0x15] == aksv
    assert await read(0x41, 2) == [0x00, 0x10]
    assert await read(0x50, 1) == [4]
    init = [2] + [r.randrange(256) for _ in range(4)]
    await link.run(link.write(SINK, [0x60] + init))
    assert sink.heard == init
    assert await read(0x70, 2) == [6, 0]
    assert await read(0x80, 6) == message
    want = ['1.4 Bksv - Receiver KSV', '1.4 An - Session random number',
            '1.4 Aksv - Transmitter KSV', '1.4 Bstatus, 0 devices, depth 0, hdmi mode True',
            'HDCP2', 'Write_Message, AKE_Init', 'RxStatus, reauth False, ready False, length 6',
            'Read_Message, AKE_Send_Cert']
    samples = b.samples(I2C_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['Read_Message, LC_Init']))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][-55 + 6]    # bit 1 of the message number
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 1.2)]),
                          want))


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_hdcp_sink(dut):
    """The chip is the display side, its host software keeps the registers."""
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('sink')
    link = await I2cTargetLink(b).open(SINK)
    regs = [r.randrange(256) for _ in range(256)]
    regs[0x40] = 0x90                                      # Bcaps: HDMI, 400 kHz allowed
    sink = Sink(regs)
    sink.answer = [7] + [r.randrange(256) for _ in range(3)]
    message = list(sink.answer)
    cocotb.start_soon(link.serve(sink, [5, 4]))
    init = [9] + [r.randrange(256) for _ in range(3)]

    def read(offset, count):
        return ['start', ('write', SINK << 1), ('write', offset), 'start',
                ('write', SINK << 1 | 1)] + [('read', k < count - 1) for k in range(count)] + [
                    'stop']
    for ops, want in ((read(0x00, 5), regs[:5]),
                      (['start', ('write', SINK << 1), ('write', 0x60)]
                       + [('write', v) for v in init] + ['stop'], [True] * 4),
                      (read(0x80, 4), message)):
        got = await i2c_controller(b, ops, half=4)
        assert got[-len(want):] == want and got[0] is True, (got, want)
        await b.wait(40)
    assert sink.heard == init, sink.heard
    check(b.samples(I2C_PINS, RATE), ['1.4 Bksv - Receiver KSV',
                                      'Write_Message, LC_Init', 'Read_Message, AKE_Send_H_prime'])
