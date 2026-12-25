"""Host side of programs/i2c_break: breakpoints on a live I2C bus.

Transport-free, like host.py: the functions build (address, words) writes and
decode words. A breakpoint is four instructions in one of the program's slots,
so the chip compares every byte by itself and the host is only needed when one
matches.
"""

from . import asm

SLOTS = 4
RESUME_FLAG = 1 << 0   # event flag 0 lets a frozen bus go on


def _words(text, base):
    return asm.assemble_one('.program slot\n' + text, base=base).words


def empty(program, slot):
    """The words of an unused slot."""
    base = program.labels['slot%d' % slot]
    nxt = base + 4
    return base, _words('    jmp %d\n    nop\n    nop\n    nop\n' % nxt, base)


def breakpoint(program, slot, device, register, read, index=0, linear=False):
    """Stop on one byte of a 7-bit `device`: the byte at `index` after the
    register pointer `register`, read or written. With `linear`, the device
    counts its pointer up, so any transfer that reaches `register` matches,
    also a read that sends no pointer and one that goes on from 0xFF to 0."""
    base = program.labels['slot%d' % slot]
    hit = program.labels['hit']
    key = (device << 1 | int(read)) << 8 | register
    if linear:
        text = ('    ld y, [%d]\n    cmp y, %d\n    jmp z, %d\n    ld y, [%d]\n'
                % (program.labels['pos'], key, hit, program.labels['index']))
    else:
        text = ('    cmp x, %d\n    jmp !z, %d\n    cmp y, %d\n    jmp z, %d\n'
                % (key, base + 4, index, hit))
    return base, _words(text, base)


def every_byte(program, slot):
    """Stop on every data byte: a single step on the wire."""
    base = program.labels['slot%d' % slot]
    return base, _words('    jmp %d\n    nop\n    nop\n    nop\n' % program.labels['hit'], base)


def full_trace(program, base):
    """A trace that loses nothing: the bus waits for the host, and each byte
    comes as two words, `event` and then `position`. It takes four free words of
    the shared memory at `base`. Returns (address, words) writes, for a time
    when no byte is passing."""
    text = '    push block\n    ld isr, [%d]\n    push block\n    ret\n' % program.labels['pos']
    push = program.labels['tracepush']
    return [(base, _words(text, base)), (push, _words('    jmp %d\n' % base, push))]


def writes(base, words):
    """The order that is safe while the program runs: a slot is emptied first
    and its first word, which arms it, goes in last."""
    off = _words('    jmp %d\n' % (base + 4), base)
    return [(base, off), (base + 1, words[1:]), (base, words[:1])]


def event(word):
    """An RX word -> (device, read, register, index, byte)."""
    return (word >> 25, bool(word >> 24 & 1), word >> 16 & 0xFF, word >> 8 & 0xFF, word & 0xFF)


def position(word):
    """The word at `pos` -> the register a device that counts up is at, or None
    if this device got no pointer of its own."""
    return None if word >> 16 else word & 0xFF
