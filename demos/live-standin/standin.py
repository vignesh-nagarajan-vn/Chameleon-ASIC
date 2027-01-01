"""A stand-in for a device that dies, in the wire.

The chip sits in an I2C bus with programs/i2c_break and learns what one device has in its
registers, from every byte that passes. When the device does not answer to its address any more,
the chip answers in its place: a read gets the last value that passed, and a write is kept. When
the device answers again, the chip steps back. No host is needed for that.

A device can die in the middle of a byte, and the rest of it is then ones. So a byte waits in
`NEW` until the device has answered once more. The kept value is the last one or the one before.

It is about 70 instructions behind a slot of i2c_break and two of its own instructions, and a
word for each byte of a register. Nothing in the program itself changes.

    install(chip, device, base)     WORDS free words at `base`. chip has write() and `program`
    chip.read(base + DEAD)          is the device gone?
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools'))
from chameleon import asm  # noqa: E402

TABLE, DEAD, NEW = 0, 32, 33        # 16 registers of up to 2 bytes. 1 if the device is gone. Two bytes that wait
CODE, WORDS = 35, 120

SOURCE = '''
    shr x, 9                    ; a data byte: X has the address byte and the register
    cmp x, %(device)d
    jmp !z, {done}
    ld y, [%(key)d]
    and y, 15
    shl y, 1
    ld x, [%(index)d]
    and x, 1
    or y, x
    ld x, [%(dead)d]
    jmp !x, {wait}
    ld x, [%(key)d]
    and x, 0x0100
    jmp !x, {store}
    ld x, [y + %(table)d]       ; a read: the byte from the table
    st x, [%(byte)d]
    jmp {done}
store:                          ; a write that only the chip has seen
    ld x, [%(byte)d]
    st x, [y + %(table)d]
    jmp {done}
wait:                           ; 1, 7 bits of the place, 8 bits of the byte
    or y, 0x80
    shl y, 8
    ld x, [%(byte)d]
    or x, y
    shr y, 8
    and y, 1
    st x, [y + %(new)d]
done:
    ld y, [%(key)d]             ; the next slot needs X and Y
    mov x, y
    and x, 0xFFFF
    ld y, [%(index)d]
    jmp %(slot)d
address:                        ; the address has gone out. ISR bit 0: nobody has answered
    ld y, [%(addr)d]
    shr y, 1
    cmp y, %(device)d
    jmp !z, {other}
    mov y, isr
    and y, 1
    st y, [%(dead)d]
    jmp z, {alive}
    mov isr, null
    jmp {forget}
alive:                          ; so what it sent before is whole
    ld x, [%(new)d]
    call {keep}
    ld x, [%(new1)d]
    call {keep}
forget:
    set x, 0
    st x, [%(new)d]
    st x, [%(new1)d]
    set x, 2                    ; the program had this in X
other:
    mov y, isr
    jmp %(addressed)d
keep:
    jmp !x, {nothing}
    mov y, x
    shr y, 8
    and y, 0x1F
    and x, 0xFF
    st x, [y + %(table)d]
nothing:
    ret
ack:                            ; the chip is about to pass the ACK on
    ld x, [%(dead)d]
    jmp !x, {real}
    ld x, [%(addr)d]
    shr x, 1
    cmp x, %(device)d
    jmp !z, {real}
    mov isr, null
real:
    mov x, isr
    jmp %(ackup)d
'''


def install(chip, device, base, slot=2):
    at = chip.program.labels
    names = dict(at, device=device, table=base + TABLE, dead=base + DEAD, new=base + NEW, new1=base + NEW + 1, slot=at['slot%d' % slot] + 4, addressed=at['addressed'] + 3, ackup=at['ackup'] + 1)
    code = asm.assemble_one('.program stand_in\n' + (SOURCE % names).replace('{', '').replace('}', ''), base=base + CODE)
    assert CODE + len(code.words) <= WORDS

    def jump(address, to):
        chip.write(address, asm.assemble_one('.program jump\n    jmp %d\n' % to, base=address).words)
    chip.write(base, [0xFF] * 32 + [0] * 3)
    chip.write(base + CODE, code.words)
    jump(at['ackup'], code.labels['ack'])
    jump(at['addressed'] + 2, code.labels['address'])
    jump(at['slot%d' % slot], base + CODE)
