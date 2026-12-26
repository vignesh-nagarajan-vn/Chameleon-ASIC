"""Self-test of the public-draw bench (draw_bench.py, draw_links.py): every
link once, before any protocol uses it. It is not a protocol of the draw."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, I2cLink, I2cRegs, i2c_device, I2C_PINS,
                        UartLink, UART_RX, uart_sender, rng, number)
from draw_links import (JtagLink, jtag_tap, OneWireLink, onewire_device, listen, talk,
                        SpiTargetLink, spi_controller, I2cTargetLink, i2c_controller)

LIMIT = dict(timeout_time=5, timeout_unit='ms')


@cocotb.test(**LIMIT)
async def chip_links_spi(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('spi')
    seen, answers = [], [r.randrange(256) for _ in range(5)]
    left = list(answers)

    def reply(got):
        if got is None:
            seen.append(None)
        elif got:
            seen.append(got[-1])
        return left.pop(0) if left and got is not None and len(got) < 2 + (len(left) > 2) else 0
    cocotb.start_soon(spi_device(b, reply))
    link = await SpiLink(b).open(1)
    got = await link.many([[1, 2, 3], [0xA5, 0x80]])
    assert seen == [1, 2, 3, None, 0xA5, 0x80, None], seen
    assert got[0] == answers[:3] and b.fights == 0, got


@cocotb.test(**LIMIT)
async def chip_links_i2c(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('i2c')
    dev = I2cRegs(0x48, [r.randrange(256) for _ in range(256)])
    want = dev.regs[3:6]
    cocotb.start_soon(i2c_device(b, dev))
    link = await I2cLink(b).open(400)
    got = await link.run(link.write(0x48, [3], stop=False) + link.read(0x48, 3)
                         + link.write(0x48, [7, 0x55]) + link.write(0x49, [1]))
    assert [g[0] for g in got[3:6]] == want and dev.regs[7] == 0x55
    assert [g[1] for g in got] == [True] * 5 + [False] + [True] * 3 + [False] * 2


@cocotb.test(**LIMIT)
async def chip_links_uart(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('uart')
    link, data = await UartLink(b).open(250e3), [r.randrange(256) for _ in range(4)]
    rx = link.receive(4)
    cocotb.start_soon(uart_sender(b, UART_RX, 250e3, data))
    await link.send(data)
    assert await rx == data


@cocotb.test(**LIMIT)
async def chip_links_jtag(dut):
    b = DrawBench(dut, await reset(dut))

    class Device:
        ir_length, ir_capture, log = 4, 1, []

        def reset(self):
            pass

        def capture(self, _ir):
            return [0xB3 >> k & 1 for k in range(8)]

        def update(self, ir, data):
            self.log.append((ir, number(data[::-1])))
    dev = Device()
    cocotb.start_soon(jtag_tap(b, dev))
    link = await JtagLink(b).open(2)
    got = await link.scans([('ir', [1, 0, 1, 0]), ('dr', [1, 1, 0, 0, 0, 0, 0, 1])])
    assert got[0] == [1, 0, 0, 0] and number(got[1][::-1]) == 0xB3
    assert dev.log == [(5, 0x83)], dev.log


@cocotb.test(**LIMIT)
async def chip_links_onewire(dut):
    b, log = DrawBench(dut, await reset(dut), scale=8), []

    def protocol():
        log.append((yield from listen(2)))
        yield from talk([0x5A, 0xC3])
    cocotb.start_soon(onewire_device(b, protocol))
    link = await OneWireLink(b).open()
    got = await link.run(['reset', ('write', [0xCC, 0x12]), ('read', 3)])
    assert got == [True, [0xCC, 0x12], [0x5A, 0xC3, 0xFF]] and log == [[0xCC, 0x12]]


@cocotb.test(**LIMIT)
async def chip_links_spi_target(dut):
    b = DrawBench(dut, await reset(dut))
    link = await SpiTargetLink(b).open()
    await b.put(link.engine, [0x81, 0x42])
    rx = cocotb.start_soon(b.get(link.engine, 3))
    assert await spi_controller(b, [1, 2, 0xF3]) == [0x81, 0x42, 0xFF]
    assert await rx == [1, 2, 0xF3]


@cocotb.test(**LIMIT)
async def chip_links_i2c_target(dut):
    b = DrawBench(dut, await reset(dut), od=I2C_PINS)
    link, dev = await I2cTargetLink(b).open(0x1D), I2cRegs(0x1D, range(100, 356))
    cocotb.start_soon(link.serve(dev, [2]))
    got = await i2c_controller(b, [
        'start', ('write', 0x3A), ('write', 5), 'start', ('write', 0x3B), ('read', 1),
        ('read', 0), 'stop', 'start', ('write', 0x50), 'stop',
        'start', ('write', 0x3A), ('write', 9), ('write', 0x77), 'stop'])
    await b.wait(60)
    assert got == [True, True, True, 105, 106, False, True, True, True]
    assert dev.regs[9] == 0x77
