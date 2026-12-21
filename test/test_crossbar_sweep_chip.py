"""Every crossbar route through the Tiny Tapeout pins (docs/architecture.md
section 5, docs/host-interface.md 3.4).

The other crossbar tests use a few routes each. These sweep the tables:
all 64 source codes on all 14 output pins, with and without inversion and
open drain; every source as an output enable; every input pin on every
input of every engine; and the four glitch filter lengths on every input
pin, with the exact latency of section 5."""

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, GATES
from chameleon import asm, host

UI_FREE = 0x1F                # ui_in[4:0]; ui_in[7:5] carry the host SPI
# After reset a lane has tx_en 0 and diff 0: line_p shows idle (1), line_n
# is 0 (architecture.md section 4, levels).
IDLE_LANES = [1, 0, 1, 0]
ENGINE_PINS = """
.program pins
.wrap_target
    pull block
    out pins, 8               ; word bits 7:0: pin values
    out pindirs, 8            ; bits 15:8: output enables
    in pins, 8                ; the engine's 8 inputs, back to the host
    push block
.wrap
"""


class Chip:
    """Pads, engine pin patterns and the value each source code should have."""

    def __init__(self, dut, spi):
        self.dut, self.spi = dut, spi
        self.pads = 0
        self.out = [0] * 4
        self.oe = [0] * 4

    def drive_pads(self, pads):
        self.pads = pads & 0x1FFF
        # The SPI driver keeps its own copy of ui_in and writes all of it.
        self.spi.ui = (self.spi.ui & ~UI_FREE) | (self.pads & UI_FREE)
        self.dut.ui_in.value = self.spi.ui
        self.dut.uio_in.value = self.pads >> 5

    def pad(self, n):
        return self.pads >> n & 1

    async def set_engines(self, out, oe):
        self.out, self.oe = list(out), list(oe)
        for e in range(4):
            await self.spi.write(host.engine_addr(e, host.TX_FIFO), [out[e] | oe[e] << 8])
        ins = []
        for e in range(4):
            ins.append((await self.spi.read(host.engine_addr(e, host.RX_FIFO)))[0])
        return ins

    def value(self, src, lanes):
        if src < 32:
            return self.out[src // 8] >> (src % 8) & 1
        if src < 36:
            return lanes[src - 32]
        if 40 <= src <= 52:
            return self.pad(src - 40)
        return 1 if src == host.SRC_CONST1 else 0

    def enable(self, src):
        if src < 32:
            return self.oe[src // 8] >> (src % 8) & 1
        return self.value(src, None)


def sample(dut):
    uo, uio, oe = (int(s.value) for s in (dut.uo_out, dut.uio_out, dut.uio_oe))
    return [uo >> n & 1 for n in range(6)] + [uio >> n & 1 for n in range(8)], \
        [oe >> n & 1 for n in range(8)]


async def start(dut):
    spi = await reset(dut)
    prog = asm.assemble_one(ENGINE_PINS, base=0x200)
    await spi.write(prog.base, prog.words)
    for e in range(4):
        await spi.write(host.engine_addr(e, host.CFG0),
                        host.cfg_words(prog.config(), 0x100, in_right=False))
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
    return spi, Chip(dut, spi)


@cocotb.test(skip=GATES)  # 20 ms of SPI traffic: the RTL run covers it
async def chip_crossbar_every_source(dut):
    """Each of the 64 codes on all 14 output pins at once, odd pins inverted;
    then each code as the output enable of all 8 bidirectional pins."""
    spi, chip = await start(dut)
    rng = random.Random(7)
    for phase in range(2):
        chip.drive_pads(rng.getrandbits(13) if phase == 0 else ~chip.pads)
        if phase == 0:
            out = [rng.getrandbits(8) for _ in range(4)]
            oe = [rng.getrandbits(8) for _ in range(4)]
        else:
            out, oe = [x ^ 0xFF for x in out], [x ^ 0xFF for x in oe]
        await chip.set_engines(out, oe)
        for src in range(64):
            await spi.write(host.xbar_out_addr(0),
                            [host.route(src, invert=bool(n % 2)) for n in range(6)])
            await spi.write(host.xbar_bidir_addr(0),
                            [host.route(src, oe_src=host.SRC_CONST1, invert=bool((6 + n) % 2))
                             for n in range(8)])
            await ClockCycles(dut.clk, 4)
            pins, oes = sample(dut)
            assert oes == [1] * 8, f'src {src}: oe {oes}'
            raw = [b ^ (n % 2) for n, b in enumerate(pins)]
            assert len(set(raw)) == 1, f'src {src}: pins disagree {pins}'
            want = chip.value(src, IDLE_LANES)
            assert raw[0] == want, f'src {src}: pins {raw[0]}, expected {want}'
        for src in range(64):
            await spi.write(host.xbar_bidir_addr(0),
                            [host.route(host.SRC_CONST1, oe_src=src)] * 8)
            await ClockCycles(dut.clk, 4)
            _, oes = sample(dut)
            assert len(set(oes)) == 1, f'oe_src {src}: pins disagree {oes}'
            if 32 <= src < 36:
                assert oes[0] == 0, f'oe_src {src}: a lane with tx_en 0 does not drive'
            else:
                assert oes[0] == chip.enable(src), f'oe_src {src}'

    # Open drain: a 1 releases the pin, a 0 drives low (enable from oe_src).
    for src in (host.SRC_CONST0, host.SRC_CONST1, 40):
        await spi.write(host.xbar_bidir_addr(0),
                        [host.route(src, oe_src=host.SRC_CONST1, open_drain=True)] * 8)
        await ClockCycles(dut.clk, 4)
        pins, oes = sample(dut)
        v = chip.value(src, None)
        assert pins[6:] == [0] * 8 and oes == [1 - v] * 8, (src, pins, oes)


@cocotb.test()
async def chip_crossbar_every_input(dut):
    """Every input pin on every input of every engine, read back through
    IN pins; input selects 13 to 15 read 0."""
    spi, chip = await start(dut)
    await spi.write(host.xbar_bidir_addr(0), [host.route(0, oe_src=host.SRC_CONST0)] * 8)
    rng = random.Random(11)
    for shift in range(13):
        sel = [[(k + shift + 3 * e) % 13 for k in range(8)] for e in range(4)]
        if shift == 0:
            sel[1][7] = None      # 15: reads 0
        for e in range(4):
            await spi.write(host.xbar_in_addr(e), [host.input_selects(sel[e])])
        for pads in (rng.getrandbits(13), None):
            chip.drive_pads(pads if pads is not None else ~chip.pads)
            await ClockCycles(dut.clk, 8)
            ins = await chip.set_engines([0] * 4, [0] * 4)
            for e in range(4):
                want = sum((chip.pad(p) if p is not None else 0) << k
                           for k, p in enumerate(sel[e]))
                assert ins[e] == want, f'shift {shift} engine {e}: {ins[e]:#x} != {want:#x}'
    await spi.write(host.xbar_in_addr(0), [0xDDDD_EEEE])
    chip.drive_pads(0x1FFF)
    await ClockCycles(dut.clk, 8)
    ins = await chip.set_engines([0] * 4, [0] * 4)
    assert ins[0] == 0, 'selects 13 and 14 read 0'


@cocotb.test()
async def chip_crossbar_every_filter(dut):
    """Each filter length on each input pin, seen through a passthrough: a
    pulse one clock shorter than the filter never arrives, a pulse of the
    filter length arrives 3 + N clocks after the pad (V-13)."""
    spi = await reset(dut)
    chip = Chip(dut, spi)
    await spi.write(host.xbar_bidir_addr(0), [host.route(0, oe_src=host.SRC_CONST0)] * 8)
    for code, n in ((1, 1), (2, 2), (3, 4), (4, 8)):
        await spi.write(host.X_FILTER_UI, [sum(code << 3 * p for p in range(5)),
                                           sum(code << 3 * p for p in range(8))])
        for batch in (range(0, 6), range(6, 12), range(12, 13)):
            await spi.write(host.xbar_out_addr(0),
                            [host.route(host.src_pass(batch[k]) if k < len(batch)
                                        else host.SRC_CONST0) for k in range(6)])
            mask = sum(1 << p for p in batch)
            for width in (n - 1, n):
                chip.drive_pads(0)
                await ClockCycles(dut.clk, 12)
                seen = []
                for t in range(width + n + 12):
                    await FallingEdge(dut.clk)
                    seen.append(int(dut.uo_out.value) & 0x3F)
                    chip.drive_pads(mask if t < width else 0)
                outs = (1 << len(batch)) - 1
                if width < n:
                    assert all(s == 0 for s in seen), f'filter {n}: pulse of {width} got through'
                else:
                    first = next(t for t, s in enumerate(seen) if s)
                    assert seen[first] == outs, f'filter {n}: pins disagree {seen[first]:#x}'
                    assert first == 3 + n, f'filter {n}: latency {first}'
                    assert sum(1 for s in seen if s == outs) == width, f'filter {n}: width'
