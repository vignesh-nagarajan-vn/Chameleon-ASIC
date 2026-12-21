"""Assembler for Chameleon .cham programs (docs/isa.md section 5).

Grammar, one statement per line:

    ; comment (also //)
    .program name        start a program
    .side_set n          SIDE_COUNT for this program (0 to 3)
    .wrap_target         WRAP_BOTTOM = address of the next instruction
    .wrap                WRAP_TOP = address of the previous instruction
    .word value          emit a 32-bit data word (a number or a label)
    label:
        op operands [side v] [delay]

Operand forms (numbers are decimal, 0x hex or 0b binary):

    nop | halt
    jmp [cond,] target          call [cond,] target       ret [cond]
        cond: always !x x-- !y y-- x!=y pin i !pin i osre !osre z !z
              c !c t !t flag i !flag i lane i !lane i txe rxf
    wait pol pin i | edge i | pattern | flag i [consume] | lane i | ticks
         [timeout]               (pol may be left out for ticks)
    set pins|pindirs, mask, value      set x|y, imm16
    out pins|pindirs|x|y|null|lane|pc|isr, n          (n = 1 to 32)
    in  pins|x|y|null|lane|crc|osr|cycles, n
    mov dst, [~|!|::]src
    pull block|noblock          push block|noblock
    lane sel k | mode m | crc reset tx|rx|both|none|n [preset a|b]
         | crc emit | line normal|se0|idle|active|n | rx arm
    evt sig mask | clr mask | irq code
    add|sub|and|or|xor|shl|shr|cmp x|y, imm16|x|y
    ld x|y|xy|osr|isr|pc, address                     (v1.4)
    st x|y|xy|osr|isr|pins|cycles, address            (v1.4)
        address: [off]  [x + off]  [y - off]  [x++ + off]  [y++]
        off is a number or a label; with x or y it wraps modulo 1024

Labels resolve to absolute addresses: base + offset. The default wrap is the
whole program. Output: a list of Program objects with words and config.

MicroPython-compatible subset: no dataclasses, no f-strings, no re.
"""

from . import isa


class AsmError(Exception):
    pass


class Program:
    def __init__(self, name, base):
        self.name = name
        self.base = base
        self.words = []
        self.src_lines = []
        self.labels = {}
        self.side_count = 0
        self.wrap_bottom = None
        self.wrap_top = None

    @property
    def entry(self):
        return self.base

    def config(self):
        """Per-program engine configuration the assembler determines."""
        return {
            'entry': self.base,
            'wrap_bottom': self.wrap_bottom,
            'wrap_top': self.wrap_top,
            'side_count': self.side_count,
        }

    def __repr__(self):
        return 'Program(%r, base=%d, %d words)' % (self.name, self.base,
                                                   len(self.words))


_IDENT_CHARS = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.'


def _is_ident(s):
    if not s or s[0].isdigit():
        return False
    for ch in s:
        if ch not in _IDENT_CHARS:
            return False
    return True


def parse_number(tok):
    """Integer from decimal, 0x, 0b or 0o text, with optional sign."""
    t = tok.strip().lower().replace('_', '')
    neg = False
    if t.startswith('-'):
        neg = True
        t = t[1:]
    elif t.startswith('+'):
        t = t[1:]
    base = 10
    if t.startswith('0x'):
        base, t = 16, t[2:]
    elif t.startswith('0b'):
        base, t = 2, t[2:]
    elif t.startswith('0o'):
        base, t = 8, t[2:]
    if not t:
        raise AsmError('bad number %r' % tok)
    digits = '0123456789abcdef'[:base]
    v = 0
    for ch in t:
        k = digits.find(ch)
        if k < 0:
            raise AsmError('bad number %r' % tok)
        v = v * base + k
    return -v if neg else v


def _num(tok, lo, hi, what):
    v = parse_number(tok)
    if v < lo or v > hi:
        raise AsmError('%s %d out of range %d..%d' % (what, v, lo, hi))
    return v


def _imm16(tok):
    v = _num(tok, -32768, 0xFFFF, 'immediate')
    return v & 0xFFFF


def _split_ops(rest):
    if not rest.strip():
        return []
    return [p.strip() for p in rest.split(',')]


def _parse_cond(text):
    toks = text.split()
    if not toks:
        raise AsmError('missing condition')
    name = toks[0].lower()
    if name not in isa.CONDS:
        raise AsmError('unknown condition %r' % toks[0])
    cond = isa.CONDS.index(name)
    idx = 0
    if cond in isa.COND_USES_IDX:
        if len(toks) != 2:
            raise AsmError('condition %s needs an index 0..7' % name)
        idx = _num(toks[1], 0, 7, 'condition index')
    elif len(toks) != 1:
        raise AsmError('condition %s takes no index' % name)
    return cond, idx


def _expect(cond, msg):
    if not cond:
        raise AsmError(msg)


def _instr_fields(mn, rest, resolve):
    """(name, fields) for one instruction. resolve(text) -> address."""
    ops = _split_ops(rest)
    if mn in ('nop', 'halt'):
        _expect(not ops, '%s takes no operands' % mn)
        return mn, {}
    if mn in ('jmp', 'call'):
        _expect(len(ops) in (1, 2), '%s needs [cond,] target' % mn)
        cond, idx = 0, 0
        if len(ops) == 2:
            cond, idx = _parse_cond(ops[0])
        return mn, {'cond': cond, 'idx': idx, 'addr': resolve(ops[-1])}
    if mn == 'ret':
        _expect(len(ops) <= 1, 'ret takes at most a condition')
        cond, idx = 0, 0
        if ops:
            cond, idx = _parse_cond(ops[0])
        return mn, {'cond': cond, 'idx': idx}
    if mn == 'wait':
        toks = rest.replace(',', ' ').split()
        _expect(toks, 'wait needs operands')
        pol = None
        if toks[0] in ('0', '1'):
            pol = int(toks[0])
            toks = toks[1:]
        _expect(toks, 'wait needs a source')
        sname = toks[0].lower()
        _expect(sname in isa.WAIT_SRCS, 'unknown wait source %r' % toks[0])
        src = isa.WAIT_SRCS.index(sname)
        if pol is None:
            _expect(sname == 'ticks', 'wait %s needs a polarity 0 or 1'
                    % sname)
            pol = 0
        toks = toks[1:]
        arg = 0
        if src in isa.WAIT_SRC_USES_IDX:
            _expect(toks, 'wait %s needs an index 0..7' % sname)
            arg = _num(toks[0], 0, 7, 'wait index')
            toks = toks[1:]
        tmo = 0
        for t in toks:
            tl = t.lower()
            if tl == 'timeout' and not tmo:
                tmo = 1
            elif tl == 'consume' and sname == 'flag' and not arg & 8:
                arg |= 8
            else:
                raise AsmError('unexpected %r in wait' % t)
        return mn, {'tmo_en': tmo, 'pol': pol, 'src': src, 'arg': arg}
    if mn == 'set':
        _expect(ops, 'set needs operands')
        d = ops[0].lower()
        _expect(d in isa.SET_DSTS, 'unknown set destination %r' % ops[0])
        dst = isa.SET_DSTS.index(d)
        if dst < 2:
            _expect(len(ops) == 3, 'set %s needs mask, value' % d)
            mask = _num(ops[1], 0, 255, 'mask')
            val = _num(ops[2], 0, 255, 'value')
            return mn, {'dst': dst, 'imm': (mask << 8) | val}
        _expect(len(ops) == 2, 'set %s needs one immediate' % d)
        return mn, {'dst': dst, 'imm': _imm16(ops[1])}
    if mn in ('out', 'in'):
        table = isa.OUT_DSTS if mn == 'out' else isa.IN_SRCS
        key = 'dst' if mn == 'out' else 'src'
        _expect(len(ops) == 2, '%s needs %s, n' % (mn, key))
        loc = ops[0].lower()
        _expect(loc in table, 'unknown %s %s %r' % (mn, key, ops[0]))
        n = _num(ops[1], 1, 32, 'bit count')
        return mn, {key: table.index(loc), 'n': n & 31}
    if mn == 'mov':
        _expect(len(ops) == 2, 'mov needs dst, src')
        d = ops[0].lower()
        _expect(d in isa.MOV_DSTS, 'unknown mov destination %r' % ops[0])
        s = ops[1].replace(' ', '').lower()
        op = 0
        if s.startswith('::'):
            op, s = 2, s[2:]
        elif s.startswith('~') or s.startswith('!'):
            op, s = 1, s[1:]
        _expect(s in isa.MOV_SRCS, 'unknown mov source %r' % ops[1])
        return mn, {'dst': isa.MOV_DSTS.index(d),
                    'src': isa.MOV_SRCS.index(s), 'op': op}
    if mn in ('pull', 'push'):
        # Bare pull/push is an error (isa.md section 8, R7).
        t = rest.strip().lower()
        _expect(t in ('block', 'noblock'),
                '%s needs block or noblock' % mn)
        return mn, {'block': 1 if t == 'block' else 0}
    if mn == 'lane':
        toks = rest.lower().replace(',', ' ').split()
        _expect(toks, 'lane needs a sub-operation')
        if toks[0] == 'sel':
            _expect(len(toks) == 2, 'lane sel needs 0 or 1')
            return mn, {'sub': 0, 'arg': _num(toks[1], 0, 1, 'lane')}
        if toks[0] == 'mode':
            _expect(len(toks) == 2, 'lane mode needs a value')
            return mn, {'sub': 1, 'arg': _num(toks[1], 0, 0x7FFF, 'mode')}
        if toks[0] == 'crc' and len(toks) >= 2 and toks[1] == 'reset':
            # isa.md 4.5 (v1.4): bit 0 TX, bit 1 RX, bit 2 preset B.
            _expect(len(toks) in (3, 5),
                    'lane crc reset needs tx, rx or both [preset a|b]')
            names = {'none': 0, 'tx': 1, 'rx': 2, 'both': 3}
            if toks[2] in names:
                a = names[toks[2]]
            else:
                a = _num(toks[2], 0, 7, 'crc reset')
            if len(toks) == 5:
                _expect(toks[3] == 'preset' and toks[4] in ('a', 'b', '0', '1'),
                        'expected preset a or preset b')
                _expect(not a & 4, 'preset given twice')
                if toks[4] in ('b', '1'):
                    a |= isa.CRC_RESET_PRESET_B
            return mn, {'sub': 2, 'arg': a}
        if toks == ['crc', 'emit']:
            return mn, {'sub': 3, 'arg': 0}
        if toks[0] == 'line':
            _expect(len(toks) == 2, 'lane line needs a state')
            if toks[1] in isa.LANE_LINE:
                a = isa.LANE_LINE.index(toks[1])
            else:
                a = _num(toks[1], 0, 3, 'line state')
            return mn, {'sub': 4, 'arg': a}
        if toks == ['rx', 'arm']:
            return mn, {'sub': 5, 'arg': 0}
        raise AsmError('unknown lane operation %r' % rest.strip())
    if mn == 'evt':
        toks = rest.replace(',', ' ').split()
        _expect(len(toks) == 2, 'evt needs action and mask')
        a = toks[0].lower()
        _expect(a in isa.EVT_ACTIONS, 'unknown evt action %r' % toks[0])
        return mn, {'action': isa.EVT_ACTIONS.index(a),
                    'mask': _num(toks[1], 0, 255, 'mask')}
    if mn in ('ld', 'st'):
        return mn, _mem_fields(mn, rest, resolve)
    if mn in isa.ALU_OPS:
        _expect(len(ops) == 2, '%s needs dst, src' % mn)
        d = ops[0].lower()
        _expect(d in ('x', 'y'), '%s destination must be x or y' % mn)
        s = ops[1].lower()
        if s in ('x', 'y'):
            return mn, {'dst': 'xy'.index(d), 'src_kind': 1,
                        'imm': 'xy'.index(s)}
        return mn, {'dst': 'xy'.index(d), 'src_kind': 0,
                    'imm': _imm16(ops[1])}
    raise AsmError('unknown instruction %r' % mn)


def _mem_fields(mn, rest, resolve):
    """Fields of `ld reg, [address]` or `st reg, [address]` (isa.md 4.7)."""
    k = rest.find(',')
    _expect(k > 0, '%s needs reg, [address]' % mn)
    reg = rest[:k].strip().lower()
    regs = isa.LD_REGS if mn == 'ld' else isa.ST_REGS
    _expect(reg in regs, 'unknown %s register %r' % (mn, reg))
    a = rest[k + 1:].strip()
    _expect(a.startswith('[') and a.endswith(']'),
            '%s address must be in brackets' % mn)
    a = a[1:-1].strip()
    _expect(a, 'empty address')
    base, inc, off = 0, 0, 0
    low = a.lower()
    head = None
    for h in ('x++', 'y++', 'x', 'y'):
        if low.startswith(h) and (len(low) == len(h) or low[len(h)] in ' +-'):
            head = h
            break
    if head is not None:
        base = 1 if head[0] == 'x' else 2
        inc = 1 if head.endswith('++') else 0
        tail = a[len(head):].strip()
        if tail:
            _expect(tail[0] in '+-', 'expected + or - after %s' % head)
            sign = -1 if tail[0] == '-' else 1
            text = tail[1:].strip()
            _expect(text, 'missing offset')
            if _is_ident(text):
                v = resolve(text)
            else:
                v = _num(text, -1023, 1023, 'offset')
            off = (sign * v) & 0x3FF
    else:
        off = resolve(a)
    return {'reg': regs.index(reg), 'base': base, 'inc': inc, 'off': off}


def _strip_comment(line):
    for mark in (';', '//'):
        k = line.find(mark)
        if k >= 0:
            line = line[:k]
    return line.strip()


def _split_suffixes(text):
    """Split 'op operands side v [d]' into (body, side or None, delay)."""
    delay = 0
    k = text.rfind('[')
    # LD and ST write their address in brackets too: a trailing bracket is
    # the delay only when an address bracket comes before it.
    mem = text.split(None, 1)[0].lower() in ('ld', 'st')
    if text.endswith(']') and not (mem and '[' not in text[:k]):
        if k < 0:
            raise AsmError('unmatched ]')
        delay = _num(text[k + 1:-1], 0, isa.MAX_DELAY, 'delay')
        text = text[:k].strip()
    side = None
    toks = text.split()
    for i in range(len(toks)):
        if toks[i].lower() == 'side':
            if i != len(toks) - 2:
                raise AsmError('side needs one value at the end')
            side = parse_number(toks[i + 1])
            text = ' '.join(toks[:i])
            break
    return text, side, delay


def assemble(source, base=0):
    """Assemble source text. Returns a list of Program objects.

    Programs are placed one after another from address `base`.
    """
    programs = []
    cur = None
    pending = []  # (program, line number, body, side, delay)
    addr = base
    lineno = 0
    for raw in source.split('\n'):
        lineno += 1
        try:
            line = _strip_comment(raw)
            # Labels, possibly followed by a statement on the same line.
            while line:
                first = line.split()[0]
                if not (first.endswith(':') and _is_ident(first[:-1])):
                    break
                if cur is None:
                    raise AsmError('label outside a .program')
                lab = first[:-1]
                if lab in cur.labels:
                    raise AsmError('duplicate label %r' % lab)
                cur.labels[lab] = addr
                line = line[len(first):].strip()
            if not line:
                continue
            toks = line.split()
            head = toks[0].lower()
            if head == '.program':
                if len(toks) != 2 or not _is_ident(toks[1]):
                    raise AsmError('.program needs a name')
                if cur is not None:
                    _finish(cur, addr)
                cur = Program(toks[1], addr)
                programs.append(cur)
                continue
            if cur is None:
                raise AsmError('statement outside a .program')
            if head == '.side_set':
                if len(toks) != 2:
                    raise AsmError('.side_set needs a count')
                if cur.words or pending and pending[-1][0] is cur:
                    raise AsmError('.side_set must come before instructions')
                cur.side_count = _num(toks[1], 0, isa.MAX_SIDE_COUNT,
                                      'side-set count')
                continue
            if head == '.wrap_target':
                if cur.wrap_bottom is not None:
                    raise AsmError('duplicate .wrap_target')
                cur.wrap_bottom = addr
                continue
            if head == '.wrap':
                if cur.wrap_top is not None:
                    raise AsmError('duplicate .wrap')
                if addr == cur.base:
                    raise AsmError('.wrap before any instruction')
                cur.wrap_top = addr - 1
                continue
            if head.startswith('.') and head != '.word':
                raise AsmError('unknown directive %r' % toks[0])
            body, side, delay = _split_suffixes(line)
            pending.append((cur, lineno, body, side, delay))
            addr += 1
            if addr > isa.PROGRAM_WORDS:
                raise AsmError('program memory full (1024 words)')
        except (AsmError, isa.IsaError) as e:
            raise AsmError('line %d: %s' % (lineno, e))
    if cur is not None:
        _finish(cur, addr)

    for prog, ln, body, side, delay in pending:
        try:
            prog.words.append(_encode_line(prog, body, side, delay))
            prog.src_lines.append(ln)
        except (AsmError, isa.IsaError) as e:
            raise AsmError('line %d: %s' % (ln, e))
    return programs


def _finish(prog, addr):
    if addr == prog.base:
        raise AsmError('program %r is empty' % prog.name)
    if prog.wrap_bottom is None:
        prog.wrap_bottom = prog.base
    if prog.wrap_top is None:
        prog.wrap_top = addr - 1
    if prog.wrap_bottom > prog.wrap_top:
        raise AsmError('program %r: .wrap_target after .wrap' % prog.name)


def _encode_line(prog, body, side, delay):
    toks = body.split(None, 1)
    mn = toks[0].lower()
    rest = toks[1] if len(toks) > 1 else ''
    def resolve(text):
        t = text.strip()
        if t in prog.labels:
            return prog.labels[t]
        if _is_ident(t):
            raise AsmError('unknown label %r' % t)
        return _num(t, 0, isa.PROGRAM_WORDS - 1, 'address')

    if mn == '.word':
        # isa.md section 5 (v1.4): a data word; a label gives its address
        # (jump tables for `ld pc`).
        if side is not None or delay:
            raise AsmError('.word takes no side or delay')
        t = rest.strip()
        if t in prog.labels:
            return prog.labels[t]
        if _is_ident(t):
            raise AsmError('unknown label %r' % t)
        return _num(t, -0x80000000, 0xFFFFFFFF, 'word') & 0xFFFFFFFF

    name, fields = _instr_fields(mn, rest, resolve)
    ss_en, ss = 0, 0
    if side is not None:
        if prog.side_count == 0:
            raise AsmError('side used without .side_set')
        if side < 0 or side >= (1 << prog.side_count):
            raise AsmError('side value %d does not fit %d pins'
                           % (side, prog.side_count))
        ss_en, ss = 1, side
    return isa.encode(name, fields, delay=delay, ss_en=ss_en, ss=ss)


def assemble_one(source, base=0):
    """Assemble source holding exactly one program."""
    progs = assemble(source, base)
    if len(progs) != 1:
        raise AsmError('expected one program, found %d' % len(progs))
    return progs[0]


def assemble_file(path, base=0):
    f = open(path)
    try:
        return assemble(f.read(), base)
    finally:
        f.close()


def main(argv=None):
    import sys
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print('usage: python -m chameleon.asm file.cham')
        return 2
    for p in assemble_file(args[0]):
        print('; %s %r' % (p.name, p.config()))
        for i in range(len(p.words)):
            print('%03x: %08x  %s' % (p.base + i, p.words[i],
                                      isa.disasm(p.words[i], p.side_count)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
