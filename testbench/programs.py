#!/usr/bin/env python3
"""Assembles the four programs of the testbench into programs.svh, so that the
testbench itself needs nothing but Verilator. --check fails if the file is stale."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'tools'))
from chameleon import asm, host  # noqa: E402

# Name, source, shift and pin settings from the README of each program
PROGRAMS = [
    ('uart_tx', 'uart_tx/uart_tx.cham', dict(pull_bits=8)),
    ('uart_rx', 'uart_rx/uart_rx.cham', dict(autopush=True)),
    ('spi', 'spi_controller/spi_stream.cham',
     dict(out_right=False, in_right=False, autopush=True, push_bits=8, out_base=1, in_base=2)),
    ('i2c', 'i2c_controller/i2c_transfer.cham',
     dict(out_right=False, in_right=False, pull_bits=16, out_base=1, in_base=1)),
]


def text():
    source = '\n'.join((ROOT / 'programs' / path).read_text() for _, path, _ in PROGRAMS)
    programs = asm.assemble(source)
    words = sum((p.words for p in programs), [])
    assert [p.base for p in programs] == [sum(len(q.words) for q in programs[:i]) for i in range(4)]
    configs = [host.cfg_words(p.config(), 0x100, **options) for p, (_, _, options) in zip(programs, PROGRAMS)]
    out = ['// Written by programs.py from programs/*.cham. Do not edit.',
           "localparam int PROGRAM_WORDS = %d;" % len(words),
           "localparam logic [31:0] PROGRAM [PROGRAM_WORDS] = '{"]
    out += ["  32'h%08x%s" % (w, ',' if i + 1 < len(words) else '') for i, w in enumerate(words)]
    out += ['};', "// Engine 0 uart_tx, 1 uart_rx, 2 spi_stream, 3 i2c_transfer: CFG0 to CFG3",
            "localparam logic [31:0] CONFIG [4][4] = '{"]
    out += ["  '{" + ', '.join("32'h%08x" % w for w in c) + '}' + (',' if i < 3 else '') for i, c in enumerate(configs)]
    return '\n'.join(out + ['};', ''])


if __name__ == '__main__':
    page = HERE / 'programs.svh'
    if '--check' in sys.argv:
        sys.exit(0 if page.read_text() == text() else 'testbench/programs.svh is stale: run testbench/programs.py')
    page.write_text(text(), newline='\n')
