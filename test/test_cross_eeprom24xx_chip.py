"""The memory of programs/eeprom24xx and controllers that end a read without a NACK.
Real ones that do it are in docs/recordings.md: the makers of two USB devices let
their controller acknowledge all 256 bytes and send STOP then, and a third one sends
STOP in the clock of the acknowledge."""

import cocotb
from cocotb.triggers import FallingEdge

from test import reset
from blind_bench import Bench, rng, ui
from i2c_bus import Controller

OWN = 0xA0


@cocotb.test()
async def cross_eeprom24xx_read_without_nack(dut):
    """Reads that end with ACK and STOP, ACK and repeated START, STOP in the
    clock of the ACK, and STOP and START in the first bit of the next byte. After
    each the memory takes the next transfer. SDA has to be free for a STOP, so the
    bytes after the last ones begin with a 1."""
    b, r = Bench(dut, await reset(dut)), rng('eeprom')
    for pin in (0, 1):
        b.drive(ui(pin), 1)
    prog = await b.load(1, 'eeprom24xx/eeprom24xx.cham', 1 / 15, ins=[ui(0), ui(1)],
                        out_right=False, in_right=False, out_base=1, in_base=1)
    data = [r.randrange(256) for _ in range(256)]
    for k in (12, 41, 73):
        data[k] |= 0x80
    await b.spi.write(prog.labels['mem'], [v << 24 for v in data])
    await b.start(1)
    await b.wait(5)

    def read(at, count, end):
        ops = [('start',), ('write', OWN), ('write', at), ('start',), ('write', OWN | 1)]
        ops += [('read', True)] * (count - 1) + [('read', end)]
        return ops
    ops = read(10, 2, True) + [('stop',)]
    ops += read(40, 1, True)                    # the next read begins with a repeated START
    ops += read(70, 3, 'stop')
    ops += read(255, 2, False) + [('stop',)]    # the usual way
    ctrl = Controller(ops, half=75)             # 400 kHz
    drive = (False, False)
    while not ctrl.done:
        await FallingEdge(dut.clk)
        oe = int(dut.uio_oe.value)
        assert not int(dut.uio_out.value) & oe & 3
        scl, sda = (int(not (drive[k] or oe >> k & 1)) for k in (0, 1))
        b.drive(ui(0), scl)
        b.drive(ui(1), sda)
        drive = ctrl.step((scl, sda))
    assert all(x[2] for x in ctrl.log if x[0] == 'write'), ctrl.log
    assert [x[1] for x in ctrl.log if x[0] == 'read'] == [
        data[k % 256] for k in (10, 11, 40, 70, 71, 72, 255, 256)], ctrl.log
