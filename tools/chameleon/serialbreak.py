"""Host side of programs/uart_break: breakpoints on a serial line.

Transport-free, like host.py. A breakpoint is four instructions in one of the
program's slots. The chip compares every byte by itself.
"""

from . import asm, host, wirebreak

SLOTS = 4
RING = 64
CLOCK = 60_000_000
empty, every_byte, writes = wirebreak.empty, wirebreak.every_byte, wirebreak.writes


def value(program, slot, byte):
    """Stop when `byte` is about to pass."""
    base = program.labels['slot%d' % slot]
    return base, wirebreak._words('    mov y, x\n    and y, 0xFF\n    cmp y, %d\n    jmp z, %d\n'
                                  % (byte, program.labels['hit']), base)


def pair(program, slot, before, byte):
    """Stop when `byte` is about to pass and `before` was the one before it."""
    base = program.labels['slot%d' % slot]
    return base, wirebreak._words('    cmp x, %d\n    jmp z, %d\n    nop\n    nop\n'
                                  % (before << 8 | byte, program.labels['hit']), base)


def configs(program, baud):
    """CFG0 onwards of the receiving and of the sending engine."""
    common = dict(in_base=0, in_right=True, out_base=0, out_right=True)
    return tuple(host.cfg_words(dict(program.config(), entry=program.labels[label]),
                                round(CLOCK / (4 * ticks * baud) * 256), **common)
                 for label, ticks in (('rx', 8), ('tx', 32)))


def waiting(program, head, tail):
    """The addresses of the bytes in the ring, the one at the stop first."""
    return [program.labels['ring'] + (tail + k) % RING for k in range((head - tail) % RING)]
