"""Assembler tests: syntax, labels, wrap, side-set, errors, and the
MicroPython-compatible subset rule."""

import ast
import os

import pytest

from chameleon import asm, isa

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
UART = os.path.join(ROOT, 'programs', 'uart_tx', 'uart_tx.cham')


def one(src, base=0):
    return asm.assemble_one('.program t\n' + src, base)


def test_uart_example_words():
    (p,) = asm.assemble_file(UART)
    assert p.name == 'uart_tx'
    assert p.config() == {'entry': 0, 'wrap_bottom': 1, 'wrap_top': 5,
                          'side_count': 1}
    assert p.labels == {'bitloop': 3}
    assert p.words == [
        (5 << 27) | (1 << 21) | (1 << 18) | (1 << 16) | 0x0101,
        # ^ set pindirs, 1, 1 side 1
        0x48260000,                                          # pull block side 1
        (5 << 27) | (1 << 22) | (1 << 21) | (2 << 16) | 7,   # set x, 7 side 0 [1]
        (6 << 27) | 1,                                       # out pins, 1
        (1 << 27) | (2 << 13) | 3,                           # jmp x--, bitloop
        (1 << 21) | (1 << 18),                               # nop side 1
    ]


def test_spec_examples_assemble():
    # The examples listed in isa.md section 5.
    p = one('.side_set 1\n'
            'out pins, 1\njmp x--, 0\nwait 1 edge 2 timeout\nadd x, 3\n'
            'mov isr, ~osr\nlane crc emit\nevt sig 0b0001 side 1 [3]\n')
    d = [isa.decode(w) for w in p.words]
    assert d[2]['tmo_en'] == 1 and d[2]['src'] == 1 and d[2]['arg'] == 2
    assert d[3]['name'] == 'add' and d[3]['imm'] == 3
    assert (d[4]['dst'], d[4]['src'], d[4]['op']) == (4, 5, 1)
    assert d[5]['sub'] == 3
    assert (d[6]['mask'], d[6]['ss_en'], d[6]['ss'], d[6]['delay']) == \
        (1, 1, 1, 3)


def test_labels_are_absolute_and_programs_stack():
    progs = asm.assemble('.program a\nl: jmp l\n.program b\nnop\nm: jmp m\n',
                         base=100)
    a, b = progs
    assert (a.base, b.base) == (100, 101)
    assert isa.decode(a.words[0])['addr'] == 100
    assert isa.decode(b.words[1])['addr'] == 102
    assert b.config()['wrap_bottom'] == 101 and b.config()['wrap_top'] == 102


def test_wrap_directives():
    p = one('nop\n.wrap_target\nnop\nnop\n.wrap\nhalt\n', base=10)
    assert (p.wrap_bottom, p.wrap_top) == (11, 12)


def test_forward_label_and_label_on_same_line():
    p = one('jmp end\nnop\nend: halt\n')
    assert isa.decode(p.words[0])['addr'] == 2


def test_conditions_with_index():
    p = one('jmp !pin 5, 0\ncall flag 7, 3\nret !lane 2\nret\n')
    d = [isa.decode(w) for w in p.words]
    assert (d[0]['cond'], d[0]['idx']) == (7, 5)
    assert (d[1]['cond'], d[1]['idx'], d[1]['addr']) == (16, 7, 3)
    assert (d[2]['cond'], d[2]['idx']) == (19, 2)
    assert d[3]['cond'] == 0


def test_negative_immediates():
    p = one('add x, -1\nset y, -2\n')
    assert isa.decode(p.words[0])['imm'] == 0xFFFF
    assert isa.decode(p.words[1])['imm'] == 0xFFFE


@pytest.mark.parametrize('src, msg', [
    ('pull\n', 'block or noblock'),
    ('push\n', 'block or noblock'),
    ('nop side 1\n', 'without .side_set'),
    ('.side_set 1\nnop side 2\n', 'does not fit'),
    ('.side_set 4\nnop\n', 'out of range'),
    ('nop [32]\n', 'out of range'),
    ('jmp nowhere\n', 'unknown label'),
    ('jmp pin, 0\n', 'needs an index'),
    ('jmp x-- 3, 0\n', 'takes no index'),
    ('out pins, 33\n', 'out of range'),
    ('out pins, 0\n', 'out of range'),
    ('wait edge 1\n', 'polarity'),
    ('wait 1 pin 0 consume\n', 'unexpected'),
    ('set pins, 1\n', 'mask, value'),
    ('mov x, bogus\n', 'unknown mov source'),
    ('frob x\n', 'unknown instruction'),
    ('l: nop\nl: nop\n', 'duplicate label'),
    ('nop\n.side_set 1\n', 'before instructions'),
    ('.bogus\n', 'unknown directive'),
])
def test_errors(src, msg):
    with pytest.raises(asm.AsmError) as e:
        one(src)
    assert msg in str(e.value)
    assert 'line' in str(e.value)


def test_statement_outside_program():
    with pytest.raises(asm.AsmError):
        asm.assemble('nop\n')


def test_word_directive():
    p = one('.word 0x68000000\n')
    assert p.words == [0x68000000]


# MicroPython lacks these; asm.py and isa.py must avoid them (PLAN section 6).
_BANNED_IMPORTS = {'dataclasses', 'typing', 're', 'enum', 'argparse'}


@pytest.mark.parametrize('mod', ['asm.py', 'isa.py'])
def test_micropython_subset(mod):
    path = os.path.join(ROOT, 'tools', 'chameleon', mod)
    tree = ast.parse(open(path).read())
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), 'f-string in %s' % mod
        if isinstance(node, ast.Import):
            for a in node.names:
                assert a.name.split('.')[0] not in _BANNED_IMPORTS
        if isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split('.')[0] not in _BANNED_IMPORTS
        assert not isinstance(node, (ast.AnnAssign, ast.Match))
