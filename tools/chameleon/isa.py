"""Chameleon ISA v1.4: one table of opcodes, fields and operand codes.

Source: docs/isa.md (ISA v1, decision D-13; v1.4, decision D-28). Used by the assembler, the
disassembler and the golden model.

MicroPython-compatible subset: no dataclasses, no f-strings, no typing.
"""

# ---------------------------------------------------------------- word layout
# isa.md section 3.
OP_HI, OP_LO = 31, 27
DELAY_HI, DELAY_LO = 26, 22
SS_EN_BIT = 21
SS_HI, SS_LO = 20, 18
OPERAND_MASK = 0x3FFFF  # bits 17:0

MAX_DELAY = 31
MAX_SIDE_COUNT = 3
PROGRAM_WORDS = 1024

# ---------------------------------------------------------------- opcodes
# isa.md section 3, opcode map.
OPCODES = {
    'nop': 0, 'jmp': 1, 'call': 2, 'ret': 3, 'wait': 4, 'set': 5,
    'out': 6, 'in': 7, 'mov': 8, 'pull': 9, 'push': 10, 'lane': 11,
    'evt': 12, 'ld': 13, 'st': 14,
    'add': 16, 'sub': 17, 'and': 18, 'or': 19, 'xor': 20, 'shl': 21,
    'shr': 22, 'cmp': 23,
    'halt': 30,
}
OP_NAMES = {}
for _k in OPCODES:
    OP_NAMES[OPCODES[_k]] = _k
RESERVED_OPS = (15, 24, 25, 26, 27, 28, 29, 31)
ALU_OPS = ('add', 'sub', 'and', 'or', 'xor', 'shl', 'shr', 'cmp')

# Operand fields per opcode: (name, hi, lo). isa.md section 4.
_FLOW = (('cond', 17, 13), ('idx', 12, 10), ('addr', 9, 0))
_ALU = (('dst', 17, 17), ('src_kind', 16, 16), ('imm', 15, 0))
# LD and ST, isa.md section 4.7 (v1.4). Bits 11:10 are unused (R6).
_MEM = (('reg', 17, 15), ('base', 14, 13), ('inc', 12, 12), ('off', 9, 0))
FIELDS = {
    'nop': (),
    'jmp': _FLOW,
    'call': _FLOW,
    'ret': (('cond', 17, 13), ('idx', 12, 10)),
    'wait': (('tmo_en', 17, 17), ('pol', 16, 16), ('src', 15, 12),
             ('arg', 11, 0)),
    'set': (('dst', 17, 16), ('imm', 15, 0)),
    'out': (('dst', 17, 15), ('n', 4, 0)),
    'in': (('src', 17, 15), ('n', 4, 0)),
    'mov': (('dst', 17, 14), ('src', 13, 10), ('op', 9, 8)),
    'pull': (('block', 17, 17),),
    'push': (('block', 17, 17),),
    'lane': (('sub', 17, 15), ('arg', 14, 0)),
    'evt': (('action', 17, 16), ('mask', 7, 0)),
    'ld': _MEM,
    'st': _MEM,
    'halt': (),
}
for _k in ALU_OPS:
    FIELDS[_k] = _ALU

# ---------------------------------------------------------------- operand codes
# Conditions, isa.md section 4.1. Index = code. 22..31 reserved.
CONDS = ('always', '!x', 'x--', '!y', 'y--', 'x!=y', 'pin', '!pin',
         'osre', '!osre', 'z', '!z', 'c', '!c', 't', '!t',
         'flag', '!flag', 'lane', '!lane', 'txe', 'rxf')
COND_USES_IDX = (6, 7, 16, 17, 18, 19)

SET_DSTS = ('pins', 'pindirs', 'x', 'y')
OUT_DSTS = ('pins', 'pindirs', 'x', 'y', 'null', 'lane', 'pc', 'isr')
IN_SRCS = ('pins', 'x', 'y', 'null', 'lane', 'crc', 'osr', 'cycles')
# MOV, isa.md section 4.2. 9..15 reserved.
MOV_DSTS = ('pins', 'pindirs', 'x', 'y', 'isr', 'osr', 'pc', 'tmo', 'lsel')
MOV_SRCS = ('pins', 'x', 'y', 'null', 'isr', 'osr', 'status', 'cycles',
            'lane')
# Destination widths in bits, used for truncation and bit reversal.
MOV_DST_WIDTH = (8, 8, 16, 16, 32, 32, 10, 16, 1)
MOV_OPS = ('', '~', '::')  # none, invert, bit-reverse; 3 reserved

# WAIT sources, isa.md section 4.3. 6..15 reserved.
WAIT_SRCS = ('pin', 'edge', 'pattern', 'flag', 'lane', 'ticks')
WAIT_SRC_USES_IDX = (0, 1, 3, 4)

# LANE sub-operations, isa.md section 4.5. 6, 7 reserved.
LANE_SUBS = ('sel', 'mode', 'crc reset', 'crc emit', 'line', 'rx arm')
LANE_LINE = ('normal', 'se0', 'idle', 'active')

# crc reset argument bits (isa.md 4.5, v1.4): 0 TX, 1 RX, 2 preset B.
CRC_RESET_TX, CRC_RESET_RX, CRC_RESET_PRESET_B = 1, 2, 4

# LD and ST, isa.md section 4.7. Index = code; later codes are reserved.
LD_REGS = ('x', 'y', 'xy', 'osr', 'isr', 'pc')           # 6, 7 reserved
ST_REGS = ('x', 'y', 'xy', 'osr', 'isr', 'pins', 'cycles')  # 7 reserved
MEM_BASES = ('abs', 'x', 'y')                            # 3 reserved

# EVT actions, isa.md section 4.6. 3 reserved.
EVT_ACTIONS = ('sig', 'clr', 'irq')

# Engine and lane status codes (isa.md sections 3, 4.1, 4.2).
STATUS_BITS = ('Z', 'C', 'T', 'OSRE', 'TXE', 'RXF')

# ---------------------------------------------------------------- helpers


class IsaError(Exception):
    pass


def bits(word, hi, lo):
    return (word >> lo) & ((1 << (hi - lo + 1)) - 1)


def field_mask(hi, lo):
    return ((1 << (hi - lo + 1)) - 1) << lo


def unused_operand_mask(name):
    """Operand bits (17:0) that no field of this opcode covers."""
    used = 0
    for f in FIELDS[name]:
        used |= field_mask(f[1], f[2])
    return OPERAND_MASK & ~used


def encode(name, fields=None, delay=0, ss_en=0, ss=0):
    """Build a 32-bit word from a mnemonic and a dict of operand fields.

    Every field of the opcode must be present (missing ones default to 0).
    Values that do not fit their field raise IsaError.
    """
    if name not in OPCODES:
        raise IsaError('unknown opcode %r' % (name,))
    if fields is None:
        fields = {}
    if delay < 0 or delay > MAX_DELAY:
        raise IsaError('delay %d out of range 0..31' % delay)
    if ss_en not in (0, 1):
        raise IsaError('ss_en must be 0 or 1')
    if ss < 0 or ss > 7:
        raise IsaError('side-set value %d out of range 0..7' % ss)
    w = OPCODES[name] << OP_LO
    w |= delay << DELAY_LO
    w |= ss_en << SS_EN_BIT
    w |= ss << SS_LO
    known = []
    for f in FIELDS[name]:
        fname, hi, lo = f
        known.append(fname)
        v = fields.get(fname, 0)
        if v < 0 or v >= (1 << (hi - lo + 1)):
            raise IsaError('%s.%s = %d does not fit bits %d:%d'
                           % (name, fname, v, hi, lo))
        w |= v << lo
    for k in fields:
        if k not in known:
            raise IsaError('%s has no field %r' % (name, k))
    return w


def decode(word):
    """Split a word into a dict: opcode, name, delay, ss_en, ss, operand fields.

    'name' is None for a reserved opcode. 'illegal' holds the reason the
    engine halts with ILLEGAL, or None. 'unused' holds operand bits that no
    field covers (ignored, isa.md section 8, R6).
    """
    word &= 0xFFFFFFFF
    op = bits(word, OP_HI, OP_LO)
    d = {
        'word': word,
        'opcode': op,
        'name': OP_NAMES.get(op),
        'delay': bits(word, DELAY_HI, DELAY_LO),
        'ss_en': bits(word, SS_EN_BIT, SS_EN_BIT),
        'ss': bits(word, SS_HI, SS_LO),
    }
    name = d['name']
    if name is None:
        d['illegal'] = 'reserved opcode %d' % op
        d['unused'] = word & OPERAND_MASK
        return d
    for f in FIELDS[name]:
        d[f[0]] = bits(word, f[1], f[2])
    d['unused'] = word & unused_operand_mask(name)
    d['illegal'] = illegal_reason(d)
    return d


def operand_fields(d):
    """The operand-field subset of a decoded dict, for encode()."""
    out = {}
    for f in FIELDS[d['name']]:
        out[f[0]] = d[f[0]]
    return out


def illegal_reason(d):
    """Reserved operand values (isa.md section 3), or None."""
    name = d['name']
    if name in ('jmp', 'call', 'ret'):
        if d['cond'] >= len(CONDS):
            return 'reserved condition %d' % d['cond']
    elif name == 'wait':
        if d['src'] >= len(WAIT_SRCS):
            return 'reserved wait source %d' % d['src']
    elif name == 'mov':
        if d['dst'] >= len(MOV_DSTS):
            return 'reserved mov destination %d' % d['dst']
        if d['src'] >= len(MOV_SRCS):
            return 'reserved mov source %d' % d['src']
        if d['op'] >= len(MOV_OPS):
            return 'reserved mov op %d' % d['op']
    elif name == 'lane':
        if d['sub'] >= len(LANE_SUBS):
            return 'reserved lane sub-operation %d' % d['sub']
    elif name == 'evt':
        if d['action'] >= len(EVT_ACTIONS):
            return 'reserved evt action %d' % d['action']
    elif name in ('ld', 'st'):
        regs = LD_REGS if name == 'ld' else ST_REGS
        if d['reg'] >= len(regs):
            return 'reserved %s register %d' % (name, d['reg'])
        if d['base'] >= len(MEM_BASES):
            return 'reserved %s base %d' % (name, d['base'])
    return None


def mem_operand_text(base, inc, off):
    """Address operand of LD and ST in assembler syntax."""
    if base == 0:
        return '[%d]' % off
    r = MEM_BASES[base] + ('++' if inc else '')
    if off:
        return '[%s + %d]' % (r, off)
    return '[%s]' % r


def _cond_text(cond, idx):
    c = CONDS[cond]
    if cond in COND_USES_IDX:
        return '%s %d' % (c, idx)
    return c


def disasm(word, side_count=MAX_SIDE_COUNT):
    """Text for one word, in the syntax asm.py accepts.

    Jump targets are printed as absolute numbers. Reserved encodings print
    as '.word 0x...'. Operand bits no field covers are not shown.
    """
    d = decode(word)
    if d['illegal'] is not None:
        return '.word 0x%08x' % d['word']
    name = d['name']
    t = name
    if name in ('jmp', 'call'):
        if d['cond'] == 0:
            t = '%s %d' % (name, d['addr'])
        else:
            t = '%s %s, %d' % (name, _cond_text(d['cond'], d['idx']),
                               d['addr'])
    elif name == 'ret':
        if d['cond'] != 0:
            t = 'ret %s' % _cond_text(d['cond'], d['idx'])
    elif name == 'wait':
        src = d['src']
        t = 'wait %d %s' % (d['pol'], WAIT_SRCS[src])
        if src in WAIT_SRC_USES_IDX:
            t += ' %d' % (d['arg'] & 7)
        if src == 3 and (d['arg'] >> 3) & 1:
            t += ' consume'
        if d['tmo_en']:
            t += ' timeout'
    elif name == 'set':
        dst = d['dst']
        if dst < 2:
            t = 'set %s, 0x%02x, 0x%02x' % (SET_DSTS[dst], d['imm'] >> 8,
                                            d['imm'] & 0xFF)
        else:
            t = 'set %s, %d' % (SET_DSTS[dst], d['imm'])
    elif name == 'out':
        t = 'out %s, %d' % (OUT_DSTS[d['dst']], d['n'] or 32)
    elif name == 'in':
        t = 'in %s, %d' % (IN_SRCS[d['src']], d['n'] or 32)
    elif name == 'mov':
        t = 'mov %s, %s%s' % (MOV_DSTS[d['dst']], MOV_OPS[d['op']],
                              MOV_SRCS[d['src']])
    elif name in ('pull', 'push'):
        t = '%s %s' % (name, 'block' if d['block'] else 'noblock')
    elif name == 'lane':
        sub = d['sub']
        a = d['arg']
        if sub == 0:
            t = 'lane sel %d' % (a & 1)
        elif sub == 1:
            t = 'lane mode 0x%04x' % a
        elif sub == 2:
            t = 'lane crc reset %s' % ('none', 'tx', 'rx', 'both')[a & 3]
            if a & CRC_RESET_PRESET_B:
                t += ' preset b'
        elif sub == 3:
            t = 'lane crc emit'
        elif sub == 4:
            t = 'lane line %s' % LANE_LINE[a & 3]
        else:
            t = 'lane rx arm'
    elif name == 'evt':
        t = 'evt %s 0x%02x' % (EVT_ACTIONS[d['action']], d['mask'])
    elif name in ('ld', 'st'):
        regs = LD_REGS if name == 'ld' else ST_REGS
        t = '%s %s, %s' % (name, regs[d['reg']],
                           mem_operand_text(d['base'], d['inc'], d['off']))
    elif name in ALU_OPS:
        dst = 'xy'[d['dst']]
        if d['src_kind']:
            t = '%s %s, %s' % (name, dst, 'xy'[d['imm'] & 1])
        else:
            t = '%s %s, %d' % (name, dst, d['imm'])
    if d['ss_en']:
        t += ' side %d' % (d['ss'] & ((1 << side_count) - 1))
    if d['delay']:
        t += ' [%d]' % d['delay']
    return t
