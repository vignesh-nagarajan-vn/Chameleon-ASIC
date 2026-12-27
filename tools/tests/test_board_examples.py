"""The words in board/examples/ are those of the programs in the library."""
import re
from pathlib import Path

import pytest

from chameleon import asm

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
