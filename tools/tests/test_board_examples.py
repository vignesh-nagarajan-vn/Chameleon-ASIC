"""The words in board/examples/ are those of the programs in the library."""
import binascii
import re
import struct
import sys
from pathlib import Path

import pytest

from chameleon import asm
from chameleon.protogen import compiler

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('script, program, table', [
    ('thermometer', 'i2c_controller/i2c_transfer', 0), ('strip', 'ws2812/ws2812_framebuffer', 3)])
def test_words(script, program, table):
    text = (ROOT / 'board' / 'examples' / (script + '.py')).read_text(encoding='utf-8')
    assert f'programs/{program}.cham' in text
    prog = asm.assemble_file(str(ROOT / 'programs' / (program + '.cham')))[0]
    words = [int(w, 16) for w in re.findall(r'0x[0-9a-f]{8}', text.split('WORDS = [')[1].split(']')[0])]
    assert words == prog.words[:len(prog.words) - table]        # the table at its end is the script's own
    config = eval(re.search(r'^CONFIG = (\{.*\})$', text, re.M)[1])
    assert config == prog.config()


def protocol(name):
    sys.path.insert(0, str(ROOT / 'board'))
    import protocols
    about, sheet = protocols.one((name, protocols.beacon()))
    return protocols, about, sheet


@pytest.mark.parametrize('name', ['ir_nec', '9', '270'])
def test_protocol_script(name):
    """The script for the board has the compiler's program, with other pins and nothing else."""
    protocols, about, sheet = protocol(name)
    build = compiler.build(protocols.sheet_of(name, protocols.beacon())[1])
    data = {}
    exec(about['code'].split('async def')[0], data)
    code = [w for line in data['PROGRAM'] for w in struct.unpack('>%dI' % (len(line) * 3 // 16), binascii.a2b_base64(line))]
    assert code == list(build.words)
    writes = [(a, list(w)) for a, w in build.writes[1:]]
    setup = [(a, list(w)) for a, w in data['SETUP']]
    assert len(setup) == len(writes)
    other = [k for k, pair in enumerate(zip(setup, writes)) if pair[0] != pair[1]]
    assert len(other) == 2 and all(setup[k][0] in range(0x1108, 0x1115) for k in other)
    assert (data['VALUES'], data['USERS']) == (build.txin, build.users)
    assert [list(f) for f in data['FRAMES']] == about['frames'] and sheet


def test_refused_protocol():
    _, about, sheet = protocol('7')
    assert about['refused'].startswith('speed') and sheet is None and 'code' not in about

