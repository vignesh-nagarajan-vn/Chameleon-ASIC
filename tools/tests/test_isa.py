"""Encoding tests: every instruction form round-trips through encode,
decode, disassembly and the assembler."""

from hypothesis import given, settings, strategies as st

from chameleon import asm, isa

u = st.integers


def _flow(name):
    def build(cond, idx, addr):
        f = {'cond': cond, 'idx': idx if cond in isa.COND_USES_IDX else 0}
        if name != 'ret':
            f['addr'] = addr
        return (name, f)
    return st.builds(build, u(0, len(isa.CONDS) - 1), u(0, 7), u(0, 1023))


def _wait(tmo, pol, src, idx, consume):
    arg = 0
    if src in isa.WAIT_SRC_USES_IDX:
        arg = idx
    if src == 3 and consume:
        arg |= 8
    return ('wait', {'tmo_en': tmo, 'pol': pol, 'src': src, 'arg': arg})


def _set(dst, imm):
    return ('set', {'dst': dst, 'imm': imm})


def _lane(sub, mode, small):
    arg = {0: small & 1, 1: mode, 2: small, 3: 0, 4: small & 3, 5: 0}[sub]
    return ('lane', {'sub': sub, 'arg': arg})


def _mem(name, reg, base, inc, off):
    # inc is ignored with an absolute address; the assembler writes 0.
    return (name, {'reg': reg, 'base': base, 'inc': inc if base else 0,
                   'off': off})


def _alu(name, dst, kind, imm):
    return (name, {'dst': dst, 'src_kind': kind,
                   'imm': (imm & 1) if kind else imm})


FORM_STRATS = {
    'nop': st.just(('nop', {})),
    'halt': st.just(('halt', {})),
    'jmp': _flow('jmp'),
    'call': _flow('call'),
    'ret': _flow('ret'),
    'wait': st.builds(_wait, u(0, 1), u(0, 1), u(0, len(isa.WAIT_SRCS) - 1),
                      u(0, 7), st.booleans()),
    'set': st.builds(_set, u(0, 3), u(0, 0xFFFF)),
    'out': st.builds(lambda d, n: ('out', {'dst': d, 'n': n}),
                     u(0, 7), u(0, 31)),
    'in': st.builds(lambda s, n: ('in', {'src': s, 'n': n}),
                    u(0, 7), u(0, 31)),
    'mov': st.builds(lambda d, s, o: ('mov', {'dst': d, 'src': s, 'op': o}),
                     u(0, len(isa.MOV_DSTS) - 1),
                     u(0, len(isa.MOV_SRCS) - 1),
                     u(0, len(isa.MOV_OPS) - 1)),
    'pull': st.builds(lambda b: ('pull', {'block': b}), u(0, 1)),
    'push': st.builds(lambda b: ('push', {'block': b}), u(0, 1)),
    'lane': st.builds(_lane, u(0, len(isa.LANE_SUBS) - 1), u(0, 0x7FFF),
                      u(0, 7)),
    'ld': st.builds(lambda r, b, i, o: _mem('ld', r, b, i, o),
                    u(0, len(isa.LD_REGS) - 1), u(0, 2), u(0, 1), u(0, 1023)),
    'st': st.builds(lambda r, b, i, o: _mem('st', r, b, i, o),
                    u(0, len(isa.ST_REGS) - 1), u(0, 2), u(0, 1), u(0, 1023)),
    'evt': st.builds(lambda a, m: ('evt', {'action': a, 'mask': m}),
                     u(0, len(isa.EVT_ACTIONS) - 1), u(0, 255)),
}
for _name in isa.ALU_OPS:
    FORM_STRATS[_name] = st.builds(_alu, st.just(_name), u(0, 1), u(0, 1),
                                   u(0, 0xFFFF))
FORMS = st.one_of(*[FORM_STRATS[k] for k in sorted(FORM_STRATS)])


@settings(max_examples=3000)
@given(FORMS, u(0, 31), st.booleans(), u(0, 7))
def test_round_trip(form, delay, ss_en, ss):
    name, fields = form
    ss = ss if ss_en else 0
    w = isa.encode(name, fields, delay=delay, ss_en=int(ss_en), ss=ss)
    assert 0 <= w <= 0xFFFFFFFF
    d = isa.decode(w)
    assert d['name'] == name
    assert d['opcode'] == isa.OPCODES[name]
    assert isa.operand_fields(d) == fields
    assert (d['delay'], d['ss_en'], d['ss']) == (delay, int(ss_en), ss)
    assert d['illegal'] is None
    assert d['unused'] == 0
    # Text round trip through the assembler.
    text = isa.disasm(w, side_count=3)
    prog = asm.assemble_one('.program t\n.side_set 3\n' + text + '\n')
    assert prog.words == [w], text


def test_forms_cover_every_opcode():
    assert set(FORM_STRATS) == set(isa.OPCODES)


@given(st.sampled_from(sorted(FORM_STRATS)), st.data())
def test_each_form_strategy_builds_its_opcode(name, data):
    assert data.draw(FORM_STRATS[name])[0] == name


def test_field_layout_from_spec():
    # Hand-computed from isa.md section 3 and 4, independent of encode().
    assert isa.encode('nop') == 0
    assert isa.encode('halt') == 30 << 27
    # jmp x--, 5 : op 1, cond 2 at 17:13, addr 5
    assert isa.encode('jmp', {'cond': 2, 'idx': 0, 'addr': 5}) == \
        (1 << 27) | (2 << 13) | 5
    # pull block side 1 with 1 side pin: op 9, ss_en, ss=1, block bit 17
    assert isa.encode('pull', {'block': 1}, ss_en=1, ss=1) == 0x48260000
    # set x, 7 side 0 [1]
    assert isa.encode('set', {'dst': 2, 'imm': 7}, delay=1, ss_en=1) == \
        (5 << 27) | (1 << 22) | (1 << 21) | (2 << 16) | 7
    # wait 1 edge 2 timeout
    assert isa.encode('wait', {'tmo_en': 1, 'pol': 1, 'src': 1,
                               'arg': 2}) == \
        (4 << 27) | (1 << 17) | (1 << 16) | (1 << 12) | 2
    # mov isr, ~osr : dst 4 at 17:14, src 5 at 13:10, op 1 at 9:8
    assert isa.encode('mov', {'dst': 4, 'src': 5, 'op': 1}) == \
        (8 << 27) | (4 << 14) | (5 << 10) | (1 << 8)


def test_reserved_encodings_are_illegal():
    for op in isa.RESERVED_OPS:
        assert isa.decode(op << 27)['illegal'] is not None
    for cond in range(22, 32):
        for name in ('jmp', 'call', 'ret'):
            w = (isa.OPCODES[name] << 27) | (cond << 13)
            assert isa.decode(w)['illegal'] is not None
    for src in range(6, 16):
        assert isa.decode((4 << 27) | (src << 12))['illegal'] is not None
    for code in range(9, 16):
        assert isa.decode((8 << 27) | (code << 14))['illegal'] is not None
        assert isa.decode((8 << 27) | (code << 10))['illegal'] is not None
    assert isa.decode((8 << 27) | (3 << 8))['illegal'] is not None
    for sub in (6, 7):
        assert isa.decode((11 << 27) | (sub << 15))['illegal'] is not None
    assert isa.decode((12 << 27) | (3 << 16))['illegal'] is not None
    assert isa.disasm(31 << 27).startswith('.word')
    # v1.4 (isa.md 4.7): LD registers 6 and 7, ST register 7, base 3.
    for reg in (6, 7):
        assert isa.decode((13 << 27) | (reg << 15))['illegal'] is not None
    assert isa.decode((14 << 27) | (7 << 15))['illegal'] is not None
    assert isa.decode((14 << 27) | (6 << 15))['illegal'] is None
    for op in (13, 14):
        assert isa.decode((op << 27) | (3 << 13))['illegal'] is not None
        assert isa.decode((op << 27) | (2 << 13))['illegal'] is None
    assert 15 in isa.RESERVED_OPS


def test_v14_field_layout_from_spec():
    # isa.md 4.7: 17:15 reg, 14:13 base, 12 inc, 11:10 unused, 9:0 off.
    p = asm.assemble_one('.program t\nld osr, [y++ + 5]\nst cycles, [0x3F0]\n'
                         'ld x, [x - 1]\nlane crc reset rx preset b\n'
                         'lane crc reset both\n')
    assert p.words[0] == (13 << 27) | (3 << 15) | (2 << 13) | (1 << 12) | 5
    assert p.words[1] == (14 << 27) | (6 << 15) | 0x3F0
    assert p.words[2] == (13 << 27) | (1 << 13) | 0x3FF
    # isa.md 4.5: crc reset bit 0 TX, bit 1 RX, bit 2 preset B.
    assert p.words[3] == (11 << 27) | (2 << 15) | 0b110
    assert p.words[4] == (11 << 27) | (2 << 15) | 0b011
    assert isa.decode((13 << 27) | (3 << 10))['unused'] == 3 << 10


@given(u(0, 0xFFFFFFFF))
def test_decode_never_crashes(w):
    d = isa.decode(w)
    if d['illegal'] is None:
        # Legal words re-encode to themselves apart from unused bits.
        back = isa.encode(d['name'], isa.operand_fields(d), d['delay'],
                          d['ss_en'], d['ss'])
        assert back | d['unused'] == w
