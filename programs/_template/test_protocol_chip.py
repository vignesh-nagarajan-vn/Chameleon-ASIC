"""<Protocol> <role> through the Tiny Tapeout pins (sealed list #<n>).

Copy to test/test_<sigrok id>_chip.py. The pass criteria are in
docs/prereg.md section 4: the listed sigrok decoder must decode the chip's
pin waveform and the test must check the decoded values, and a negative
control must show that the check can fail."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'uart'            # the decoder named in the sealed list
PROGRAM = os.path.join(ROOT, 'programs', '_template', 'protocol.cham')
DIV = 0x100                   # 16.8: one tick is DIV / 256 slots of 4 clocks
ENGINE = 0                    # engine 0 pins 5:0 drive uo_out[5:0]


async def start(dut, cfg=None):
    """Load the program, configure the engine and start it. Returns the SPI
    host."""
    spi = await reset(dut)
    prog = asm.assemble_file(PROGRAM)[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(ENGINE, host.CFG0),
                    host.cfg_words(prog.config(), DIV, **(cfg or {})))
    await spi.write(host.engine_addr(ENGINE, host.CONTROL), [host.CTRL_START])
    return spi


async def record(dut, clocks, pins=0xFF):
    """One sample per clock of uo_out & pins, for sigrok. Start it before
    the traffic and leave idle time before and after: decoders need it."""
    samples = []
    for _ in range(clocks):
        await FallingEdge(dut.clk)
        samples.append(int(dut.uo_out.value) & pins)
    return samples


def decoded(samples, channels, options=None):
    """The listed decoder's Python output: (start, end, data) tuples.
    A stacked decoder runs with oracle.decode_stacked on the lower one's
    output."""
    return oracle.decode(SIGROK_ID, samples, CLOCK_HZ, channels, options)


@cocotb.test(skip=True)       # remove skip=True; use skip=oracle is None
async def chip_protocol(dut):
    """Send known values and check what the decoder reads back."""
    spi = await start(dut)
    recording = cocotb.start_soon(record(dut, 20_000, pins=1))
    await spi.write(host.engine_addr(ENGINE, host.TX_FIFO), [0xA5])
    await ClockCycles(dut.clk, 100)
    samples = await recording
    out = decoded(samples, {'rx': 0})
    assert out, 'replace with checks of the decoded values'


@cocotb.test(skip=True)
async def chip_protocol_negative(dut):
    """The check that must fail: corrupt the data or the waveform on purpose
    (a flipped bit, a bad checksum, a timing violation) and check that the
    decoder or the test reports it."""
    raise NotImplementedError
