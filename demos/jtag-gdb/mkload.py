"""Assemble programs/jtag and write the load file the harness sends over host
SPI: the program words, then CFG0 to CFG3 for engine 0 with the configuration
the program's README defines (OUT_RIGHT, AUTOPULL, PULL_BITS 32, IN_RIGHT,
AUTOPUSH, PUSH_BITS 16, SIDE_BASE 0, OUT_BASE 1, IN_BASE 3) and DIV 1.0."""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon import asm, host  # noqa: E402

DIV_1_0 = 0x100  # 16.8 fixed point: one tick per engine slot, 4 clocks


def main():
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'jtag', 'jtag.cham'))[0]
    cfg = host.cfg_words(prog.config(), DIV_1_0, out_right=True, in_right=True,
                         autopull=True, autopush=True, pull_bits=32, push_bits=16,
                         side_base=0, out_base=1, in_base=3)
    lines = ['base %x' % prog.base]
    lines += ['word %08x' % w for w in prog.words]
    lines += ['cfg %08x' % w for w in cfg]
    sys.stdout.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
