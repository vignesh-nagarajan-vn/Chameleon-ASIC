"""JTAG controller through the chip pins against a TAP model (blind protocol
challenge: written after the RTL freeze). Reads IDCODE, then loads BYPASS
through an IR scan and checks the one-bit bypass delay."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

IDCODE = 0x1BADB0A7  # bit 0 must be 1 (IEEE 1149.1)
IR_LEN = 4
BYPASS, IDCODE_IR = 0xF, 0x1

# TAP state: (next if TMS = 0, next if TMS = 1)
NEXT = {
    'TLR': ('RTI', 'TLR'), 'RTI': ('RTI', 'SDS'),
    'SDS': ('CDR', 'SIS'), 'CDR': ('SDR', 'E1D'), 'SDR': ('SDR', 'E1D'),
    'E1D': ('PDR', 'UDR'), 'PDR': ('PDR', 'E2D'), 'E2D': ('SDR', 'UDR'),
    'UDR': ('RTI', 'SDS'),
    'SIS': ('CIR', 'TLR'), 'CIR': ('SIR', 'E1I'), 'SIR': ('SIR', 'E1I'),
    'E1I': ('PIR', 'UIR'), 'PIR': ('PIR', 'E2I'), 'E2I': ('SIR', 'UIR'),
    'UIR': ('RTI', 'SDS'),
}


class Tap:
    """IEEE 1149.1 TAP with IDCODE and BYPASS, IR capture value 0b0001."""

    def __init__(self):
        self.state, self.ir, self.shift, self.width, self.tdo = 'TLR', IDCODE_IR, 0, 0, 0

    def rise(self, tms, tdi):
        s = self.state
        if s in ('SDR', 'SIR'):
            self.shift = (self.shift >> 1) | (tdi << (self.width - 1))
        nxt = NEXT[s][tms]
        if nxt == 'TLR':
            self.ir = IDCODE_IR
        elif nxt == 'CDR':
            self.shift, self.width = (IDCODE, 32) if self.ir == IDCODE_IR else (0, 1)
        elif nxt == 'CIR':
            self.shift, self.width = 0b0001, IR_LEN
        elif nxt == 'UIR':
            self.ir = self.shift
        self.state = nxt

    def fall(self):
        if self.state in ('SDR', 'SIR'):
            self.tdo = self.shift & 1


@cocotb.test()
async def chip_jtag(dut):
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'jtag', 'jtag.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(prog.config(), 0x400, autopull=True,
                                   autopush=True, push_bits=16, side_base=0,
                                   out_base=1, in_base=3))

    tms, tdi = [], []

    def clock(t, d=0):
        tms.append(t)
        tdi.append(d)

    for _ in range(5):
        clock(1)                       # Test-Logic-Reset
    clock(0)                           # Run-Test/Idle
    clock(1); clock(0); clock(0)       # Select-DR, Capture-DR, Shift-DR
    dr_start = len(tms)
    for k in range(32):
        clock(1 if k == 31 else 0)     # shift IDCODE, exit on the last bit
    clock(1); clock(0)                 # Update-DR, Idle
    clock(1); clock(1); clock(0); clock(0)  # Select-DR, Select-IR, Capture-IR, Shift-IR
    ir_start = len(tms)
    for k in range(IR_LEN):
        clock(1 if k == IR_LEN - 1 else 0, (BYPASS >> k) & 1)
    clock(1); clock(0)                 # Update-IR, Idle
    clock(1); clock(0); clock(0)       # Shift-DR, now through BYPASS
    pattern = [1, 0, 1, 1, 0, 0, 1, 0, 1]
    by_start = len(tms)
    for k, b in enumerate(pattern + [0]):
        clock(1 if k == len(pattern) else 0, b)
    clock(1); clock(0)

    tap, samples = Tap(), []

    async def target():
        prev = 0
        while True:
            await FallingEdge(dut.clk)
            out = int(dut.uio_out.value)
            tck, t, d = out & 1, (out >> 1) & 1, (out >> 2) & 1
            if tck and not prev:
                tap.rise(t, d)
            if prev and not tck:
                tap.fall()
            spi._pin(3, tap.tdo)
            samples.append(d | (tap.tdo << 1) | (tck << 2) | (t << 3))
            prev = tck

    probing = cocotb.start_soon(target())
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    words = host.jtag_words(tms, tdi)
    replies = []
    for w in words:
        await spi.write(host.engine_addr(1, host.TX_FIFO), [w])
        await ClockCycles(dut.clk, 16 * 4 * 16 + 256)  # 16 bits of 4 ticks of 16 clocks
        replies += await spi.read(host.engine_addr(1, host.RX_FIFO), 1)
    probing.cancel()

    tdo = host.jtag_tdo(replies, len(tms))
    idcode = sum(b << k for k, b in enumerate(tdo[dr_start:dr_start + 32]))
    assert idcode == IDCODE, hex(idcode)
    ir_capture = sum(b << k for k, b in enumerate(tdo[ir_start:ir_start + IR_LEN]))
    assert ir_capture == 0b0001, bin(ir_capture)
    assert tap.ir == BYPASS
    # BYPASS is one flop: TDO repeats TDI one clock later, after a 0 from capture.
    assert tdo[by_start:by_start + len(pattern) + 1] == [0] + pattern
    assert tap.state == 'RTI'

    if oracle is not None:
        out = oracle.decode('jtag', samples, CLOCK_HZ,
                            {'tdi': 0, 'tdo': 1, 'tck': 2, 'tms': 3})
        got = {}
        for _, _, (kind, data) in out:
            if kind in ('DR TDO', 'IR TDI', 'IR TDO'):
                got.setdefault(kind, []).append(int(data[0], 2))
        assert got['DR TDO'][0] == IDCODE
        assert got['IR TDI'] == [BYPASS]
        assert got['IR TDO'] == [0b0001]
