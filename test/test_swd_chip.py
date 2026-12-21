"""SWD controller through the chip pins against an SWD target model (blind
protocol challenge: written after the RTL freeze). Line reset and the
JTAG-to-SWD switch, a DPIDR read, a write and read back, a WAIT answer whose
write data the engine must drop, and a read with a bad parity bit."""

import os
import re

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

DPIDR = 0x2BA01477
OK, WAIT = [1, 0, 0], [0, 1, 0]
E79E = ''.join(str((0xE79E >> i) & 1) for i in range(16))
SWITCHED = re.compile('1{50,}' + E79E + '1{50,}0$')


def swd_target(regs, log, script):
    """Generator: send() the SWDIO value sampled at each SWCLK rise; it
    yields what the target drives after that rise (None to release).
    `script` holds per-transaction overrides: 'wait' or 'bad_parity'."""
    seen = ''
    b = yield None
    while not SWITCHED.search(seen):
        seen = (seen + str(b))[-400:]
        b = yield None
    while True:
        while b != 1:
            b = yield None
        req = [b]
        for _ in range(7):
            b = yield None
            req.append(b)
        apndp, rnw, addr = req[1], req[2], (req[3] << 2) | (req[4] << 3)
        assert req[6] == 0 and req[7] == 1, req
        assert sum(req[1:5]) % 2 == req[5], 'request parity'
        mode = script.pop(0) if script else None
        ack = WAIT if mode == 'wait' else OK
        yield None                      # turnaround (after the park bit)
        for bit in ack:
            b = yield bit
        if ack != OK:
            log.append(('wait', apndp, rnw, addr))
            yield None                  # turnaround: the line floats high
            b = yield None              # first bit of the next request
            continue
        if rnw:
            value = regs.get((apndp, addr), 0)
            bits = [(value >> i) & 1 for i in range(32)]
            parity = sum(bits) % 2 ^ (mode == 'bad_parity')
            for bit in bits + [parity]:
                b = yield bit
            log.append(('read', apndp, addr, value))
            yield None                  # turnaround: the line floats high
            b = yield None              # first bit of the next request
        else:
            yield None                  # turnaround
            data = []
            for _ in range(33):
                b = yield None
                data.append(b)
            value = sum(bit << i for i, bit in enumerate(data[:32]))
            assert sum(data[:32]) % 2 == data[32], 'write parity'
            regs[(apndp, addr)] = value
            log.append(('write', apndp, addr, value))
            b = yield None


@cocotb.test()
async def chip_swd(dut):
    spi = await reset(dut)
    spi._pin(1, 1)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'swd', 'swd.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(prog.config(), 0x100, out_right=True, in_right=False,
                                   side_base=0, out_base=1, in_base=1))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])

    regs, log, script = {(0, 0x0): DPIDR, (0, 0xC): 0}, [], []
    target = swd_target(regs, log, script)
    next(target)
    samples = []

    async def bus():
        prev, drive = 0, None
        while True:
            await FallingEdge(dut.clk)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            clk = out & 1
            host_drives = bool(oe & 2)
            assert not (host_drives and drive is not None), 'SWDIO contention'
            line = (out >> 1) & 1 if host_drives else (1 if drive is None else drive)
            if clk and not prev:
                drive = target.send(line)
                line = (out >> 1) & 1 if host_drives else (1 if drive is None else drive)
            spi._pin(1, line)
            samples.append(clk | line << 1)
            prev = clk

    probing = cocotb.start_soon(bus())

    async def send(words, replies=0):
        for w in words:
            await spi.write(host.engine_addr(1, host.TX_FIFO), [w])
            await ClockCycles(dut.clk, 40 * 16 + 400)
        return await spi.read(host.engine_addr(1, host.RX_FIFO), replies) if replies else []

    await send(host.swd_line_reset())
    data, status = await send([host.swd_request(0, 1, 0x0)], 2)
    assert (data, status) == (DPIDR, 0b100), (hex(data), bin(status))

    status, = await send([host.swd_request(0, 0, 0xC), 0xCAFEF00D], 1)
    assert status == 0b100
    assert regs[(0, 0xC)] == 0xCAFEF00D
    data, status = await send([host.swd_request(0, 1, 0xC)], 2)
    assert (data, status) == (0xCAFEF00D, 0b100)

    script.append('wait')
    status, = await send([host.swd_request(1, 0, 0x4), 0xDEADBEEF], 1)
    assert status == 0b010, bin(status)
    assert (1, 0x4) not in regs, 'write data after WAIT must be dropped'

    script.append('bad_parity')
    data, status = await send([host.swd_request(0, 1, 0x0)], 2)
    assert (data, status) == (DPIDR, 0b1100), bin(status)

    data, status = await send([host.swd_request(0, 1, 0x0)], 2)
    assert (data, status) == (DPIDR, 0b100), 'recovers after WAIT and parity error'
    probing.cancel()
    assert [e[0] for e in log] == ['read', 'write', 'read', 'wait', 'read', 'read']

    if oracle is not None:
        out = oracle.decode('swd', samples, CLOCK_HZ, {'swclk': 0, 'swdio': 1},
                            annotations=True)
        texts = [t[0] for _, _, (_, t) in out]
        assert 'JTAG->SWD' in texts
        for word in ('0x%08x' % DPIDR, '0xcafef00d'):
            assert word in texts, (word, texts[:40])
        assert texts.count('WAIT') == 1 and '0xdeadbeef' not in texts
