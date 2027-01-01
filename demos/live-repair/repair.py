"""A repair that stays in the wire: the chip changes one byte of a live I2C bus by itself.

programs/i2c_break has four slots that compare every byte. A breakpoint jumps from its slot
to `hit`, which stops the bus and asks the host. A repair jumps to a few instructions of its
own. They change the byte and go on to the next slot. So the host is not needed any more, and
the bus does not wait for it.

    install(chip, slot, place, rule)    chip has write(address, words) and `program`

A place is (device, register, read, index): the index-th byte after the register number. A
rule says what happens to the byte there. All of them are programs, and the host makes them:

    always(0x38)            it becomes 0x38
    instead_of(0x30, 0x38)  a 0x30 becomes 0x38, and every other value passes
    bits(0xBF, 0x00)        the byte AND the first number, OR the second
    at_most(80)             a larger number becomes 80
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools'))
from chameleon import asm, wirebreak  # noqa: E402

ROOM = 12       # words for each repair
FREE = 240      # behind the program (230 words) and the six of wirebreak.full_trace


def always(value):
    return '    set x, %d\n' % value


def instead_of(wrong, right):
    return '    cmp x, %d\n    jmp !z, {done}\n    set x, %d\n' % (wrong, right)


def bits(keep, put):
    return '    and x, %d\n    or x, %d\n' % (keep, put)


def at_most(limit):
    return '    cmp x, %d\n    jmp !c, {done}\n    set x, %d\n' % (limit + 1, limit)


def words(program, slot, place, rule, base=None):
    """[(address, words)] in the order that is safe while bytes pass: the slot comes last."""
    device, register, read, index = place
    at = program.labels
    base = program.base + FREE + ROOM * slot if base is None else base
    rows = 1 + rule.count('\n')
    text = '    ld x, [%d]\n' % at['byte'] + rule.format(done=base + rows) + (
        '    st x, [%d]\n    ld y, [%d]\n    mov x, y\n    and x, 0xFFFF\n    ld y, [%d]\n    jmp %d\n' % (   # as `check` left them
            at['byte'], at['key'], at['index'], at['slot%d' % slot] + 4))
    code = asm.assemble_one('.program repair\n' + text, base=base).words
    assert len(code) <= ROOM
    key = (device << 1 | int(read)) << 8 | register
    here = at['slot%d' % slot]
    match = asm.assemble_one('.program slot\n    cmp x, %d\n    jmp !z, %d\n    cmp y, %d\n    jmp z, %d\n' % (
        key, here + 4, index, base), base=here).words
    return [*wirebreak.writes(*wirebreak.empty(program, slot)), (base, code), *wirebreak.writes(here, match)]


def install(chip, slot, place, rule):
    for address, part in words(chip.program, slot, place, rule):
        chip.write(address, part)


def remove(chip, slot):
    for address, part in wirebreak.writes(*wirebreak.empty(chip.program, slot)):
        chip.write(address, part)


def quiet(chip):
    """No trace: nothing waits for the host, and the host does not have to be there."""
    push = chip.program.labels['tracepush']
    chip.write(push, asm.assemble_one('.program quiet\n    nop\n', base=push).words)
