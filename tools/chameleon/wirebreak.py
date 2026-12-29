"""Host side of programs/i2c_break: breakpoints on a live I2C bus.

Transport-free, like host.py: the functions build (address, words) writes and
decode words. A breakpoint is four instructions in one of the program's slots,
so the chip compares every byte by itself and the host is only needed when one
matches.
"""

from . import asm

SLOTS = 4
RESUME_FLAG = 1 << 0   # event flag 0 lets a frozen bus go on
POSITIONS = 32 + 128   # words that `positions` takes
NOBODY = 0x01          # an address byte that no device answers to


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
    comes as two words, for `full_event`. It takes six free words of the shared
    memory at `base`. Returns (address, words) writes, for a time
    when no byte is passing."""
    text = ('    ld isr, [%d]\n    push block\n    ld isr, [%d]\n    in x, 8\n'      # X: the byte
            '    push block\n    ret\n' % (program.labels['key'], program.labels['pos']))
    push = program.labels['tracepush']
    return [(base, _words(text, base)), (push, _words('    jmp %d\n' % base, push))]


def positions(program, base):
    """One register pointer for each device, not one for the bus. Then a read without a pointer stops
    also after a transfer with another device. At each address byte the program puts the pointer
    of the last device into a table of 128 words, and gets that of the next one. It takes
    POSITIONS free words of the shared memory at `base`. Returns (address, words) writes, for a
    time when no byte is passing."""
    text = '''
        ld x, [%(addr)d]
        shr x, 1
        ld y, [%(owner)d]
        shr y, 9
        cmp x, y
        jmp z, %(dsend)d
        ld x, [%(reg)d]           ; the last device: ones, next register, pointer
        shl x, 8
        ld y, [%(ptr)d]
        or x, y
        mov isr, ~null
        in x, 16
        ld y, [%(owner)d]
        shr y, 9
        st isr, [y + %(table)d]
        ld y, [%(addr)d]          ; the next one
        shr y, 1
        ld osr, [y + %(table)d]
        shl y, 9
        out x, 16
        jmp !x, %(unknown)d
        st y, [%(owner)d]
        out x, 16
        mov y, x
        and y, 0xFF
        st y, [%(ptr)d]
        shr x, 8
        st x, [%(reg)d]
        jmp %(dsend)d
        set y, 0                  ; it got no pointer yet
        st y, [%(owner)d]
        jmp %(dsend)d
'''
    code = POSITIONS - 128
    words = _words(text % dict(program.labels, unknown=base + 29, table=base + code), base)
    assert len(words) == code
    at = program.labels['addressed']
    return [(base + code, [0] * 128), (base, words), (at, _words('    call %d\n' % base, at))]


def writes(base, words):
    """The order that is safe while the program runs: a slot is emptied first
    and its first word, which arms it, goes in last."""
    off = _words('    jmp %d\n' % (base + 4), base)
    return [(base, off), (base + 1, words[1:]), (base, words[:1])]


def event(word):
    """An RX word -> (device, read, register, index, byte)."""
    return (word >> 25, bool(word >> 24 & 1), word >> 16 & 0xFF, word >> 8 & 0xFF, word & 0xFF)


def full_event(key, rest):
    """The two words of a full trace -> (device, read, register, index, byte,
    position). The index has 16 bits here, not 8."""
    return (key >> 9 & 0x7F, bool(key >> 8 & 1), key & 0xFF, key >> 16, rest & 0xFF,
            position(rest >> 8))


def position(word):
    """The word at `pos` -> the register a device that counts up is at, or None
    if this device got no pointer of its own."""
    return None if word >> 8 == NOBODY else word & 0xFF
