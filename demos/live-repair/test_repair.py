"""The repair's own instructions, and that no number on the page is stale."""

import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repair                               # noqa: E402
from chameleon import asm, model, wirebreak  # noqa: E402

PROGRAM = asm.assemble_file(os.path.join(HERE, '../../programs/i2c_break/i2c_break.cham'))[0]
PLACE = (0x48, 0x01, False, 1)


@pytest.mark.parametrize('rule, became', [
    (repair.always(7), {0: 7, 7: 7, 255: 7}), (repair.instead_of(3, 9), {3: 9, 2: 2, 9: 9}),
    (repair.bits(0xBF, 0x01), {0x40: 0x01, 0xFF: 0xBF, 0x00: 0x01}), (repair.at_most(80), {79: 79, 80: 80, 81: 80, 255: 80, 0: 0})])
@pytest.mark.parametrize('slot', range(3))
def test_rule(rule, became, slot):
    """The slots run on the golden model, from the first one to the end, with a byte that is
    the one to repair, and with its neighbours, which have to stay."""
    for byte, wanted in became.items():
        for (register, index), expected in {(1, 1): wanted, (1, 2): byte, (2, 1): byte}.items():
            assert walk(slot, rule, byte, 0x48 << 9 | register, index) == expected


def walk(slot, rule, byte, key, index):
    """From `compare` to `miss`, and what is then in the place of the byte."""
    labels, chip = PROGRAM.labels, model.Model()
    chip.load_program(0, PROGRAM, entry=900)
    for address, words in repair.words(PROGRAM, slot, PLACE, rule):
        chip.load(words, address)
    chip.load(asm.assemble_one('.program begin\n    ld y, [%d]\n    mov x, y\n    and x, 0xFFFF\n    jmp %d\n' % (
        labels['key'], labels['compare']), base=900).words, 900)
    chip.load(asm.assemble_one('.program end\n    halt\n', base=labels['miss']).words, labels['miss'])
    chip.load([byte], labels['byte'])
    chip.load([index << 16 | key], labels['key'])
    chip.load([index], labels['index'])
    chip.start_before(0)
    for _ in range(400):
        chip.step()
    engine = chip.engines[0]
    assert engine.status == model.HALTED and (engine.x, engine.y) == (key, index)      # the next slot needs them
    return chip.mem[labels['byte']]


def test_the_page_is_not_stale():
    subprocess.run([sys.executable, os.path.join(HERE, 'page.py'), '--check'], check=True)
