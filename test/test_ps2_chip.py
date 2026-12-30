"""PS/2 device-to-host frames through the chip pins on an open-drain bus
(blind protocol challenge: written after the RTL freeze)."""

import os

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

US = CLOCK_HZ / 1e6 / 4  # samples per us
CODES = [0x1C, 0xF0, 0x1C]  # 'A' make and break: parity bit 0, then 1


@cocotb.test()
async def chip_ps2_device(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    spi._pin(1, 1)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'ps2', 'ps2_device.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(prog.config(), 0x3840, out_base=1, in_base=0))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])

    state = {'inhibit': True}
    samples = []

    async def bus():
        while True:
            await ClockCycles(dut.clk, 4, rising=False)  # sample every 4 clocks, 67 ns
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            # Open drain with pull-ups: a line is low if anyone drives a 0.
            clk = 0 if state['inhibit'] or (oe & 1 and not out & 1) else 1
            data = 0 if (oe & 2 and not out & 2) else 1
            assert not (oe & 3 and out & oe & 3), 'drove a 1 on an open-drain line'
            spi._pin(0, clk)
            spi._pin(1, data)
            samples.append(clk | data << 1)

    probing = cocotb.start_soon(bus())
    await spi.write(host.engine_addr(1, host.TX_FIFO), CODES[:2])  # held by inhibit
    await ClockCycles(dut.clk, round(200 * CLOCK_HZ / 1e6))
    inhibited = list(samples)
    state['inhibit'] = False
    await spi.write(host.engine_addr(1, host.TX_FIFO), CODES[2:])
    await ClockCycles(dut.clk, round(len(CODES) * 830 * CLOCK_HZ / 1e6))
    probing.cancel()

    assert all(s >> 1 for s in inhibited), 'DATA moved while the host inhibited'

    clk = [s & 1 for s in samples]
    data = [s >> 1 for s in samples]
    falls = [k for k in range(1, len(clk)) if clk[k - 1] and not clk[k]]
    assert len(falls) == 11 * len(CODES), len(falls)
    for n, code in enumerate(CODES):
        f = falls[11 * n:11 * n + 11]
        bits = [data[k] for k in f]
        assert bits[0] == 0 and bits[10] == 1, bits
        assert sum(b << i for i, b in enumerate(bits[1:9])) == code
        assert (sum(bits[1:10]) % 2) == 1, 'odd parity'
        # Clock timing: 30 us low, 2.3 us more on a slow line, and about 64 us period (15.7 kHz).
        rise = clk.index(1, f[0])
        assert 29 < (rise - f[0]) / US < 34, (rise - f[0]) / US
        periods = [(b - a) / US for a, b in zip(f, f[1:])]
        assert all(55 <= p <= 100 for p in periods), periods
        # DATA changes only while CLK is high.
        for k in range(f[0], f[-1]):
            if data[k] != data[k - 1]:
                assert clk[k], 'DATA changed while CLK was low'

    if oracle is not None:
        words, parity = [], []
        for n in range(len(CODES)):
            f = falls[11 * n:11 * n + 11]
            frame = samples[f[0] - round(20 * US):f[-1] + round(60 * US)]
            # sigrok's ps2 decoder emits a frame at the next falling CLK edge.
            frame += [0b11] * round(20 * US) + [0b10] * round(20 * US) + [0b11] * 10
            for _, _, (ann, texts) in oracle.decode('ps2', frame, CLOCK_HZ / 4,
                                                    {'clk': 0, 'data': 1},
                                                    annotations=True):
                if ann == 6:
                    words.append(int(texts[-1], 16))
                if ann in (3, 4):
                    parity.append(ann == 3)
        assert words == CODES
        assert parity == [True] * len(CODES)
