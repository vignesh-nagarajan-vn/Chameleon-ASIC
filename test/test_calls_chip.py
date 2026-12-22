"""A call inside a call, through the pins (docs/isa.md: CALL, RET, 2-deep
stack). Every routine shifts its own digit into ISR, so the word the host
reads is the order in which the code ran. A third call finds the stack full:
the engine halts with STACK on that instruction, which has no other effect."""

import cocotb
from cocotb.triggers import ClockCycles

from test import reset
from chameleon import asm, host

PROGRAM = '''.program calls
    call outer
    set x, 5
    in x, 4
    push block
    halt
outer: set x, 1
    in x, 4
    call inner
    set x, 4
    in x, 4
    ret
inner: set x, 2
    in x, 4
    %s
    set x, 3
    in x, 4
    ret
'''
THIRD_CALL = 13            # word of the %s above
PC, ISR, STATUS = 0, 4, 5  # debug registers (architecture.md 2)
HALTED, STACK = 2, 4       # run states, STATUS bits 2:0

# Bases that put different bits in the two return addresses of each engine.
BASES = {0: 0x000, 1: 0x155, 2: 0x2AA, 3: 0x3EF}
TOO_DEEP = 2


@cocotb.test()
async def chip_nested_calls(dut):
    spi = await reset(dut)
    for e, base in BASES.items():
        prog = asm.assemble_one(PROGRAM % ('call outer' if e == TOO_DEEP else 'nop'), base)
        await spi.write(base, prog.words)
        await spi.write(host.engine_addr(e, host.CFG0),
                        host.cfg_words(prog.config(), 0x100, in_right=False))
    for e in BASES:
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 400)

    async def debug(e, reg):
        return (await spi.read(host.engine_addr(e, host.DEBUG0) + reg, 1))[0]

    for e, base in BASES.items():
        state = await debug(e, STATUS) & 7
        fifo = (await spi.read(host.engine_addr(e, host.RX_FIFO), 1))[0]
        if e == TOO_DEEP:
            assert state == STACK, f'engine {e}: state {state}'
            assert await debug(e, PC) == base + THIRD_CALL
            assert await debug(e, ISR) == 0x12, 'the third call ran something'
            assert fifo == 0, 'the halted engine pushed'
        else:
            assert state == HALTED, f'engine {e}: state {state}'
            assert fifo == 0x12345, f'engine {e} ran in the order {fifo:x}'
