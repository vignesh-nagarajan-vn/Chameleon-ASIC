#!/usr/bin/env python3
"""The two places where the frozen chip differs from docs/isa.md, simulated.

    python3 formal/isa/deviations.py          # needs formal/build/engine_block.v

Runs the same two programs on the RTL (Icarus Verilog) and on the golden
model, and prints both answers. Exit code 0 if they differ as docs/ai-log.md
says (B-04 and B-05): the chip is frozen, so a change here is news.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from chameleon.model import Model  # noqa: E402

WAIT_EDGE, WAIT_TIMED, PULL = 0x20011000, 0x20030000, 0x48020000


def model_b04():
    """A pin rises before a reserved word halts the engine. Is it an edge?"""
    m = Model()
    m.load([0, 0xF8000000, 0x08000002])
    m.start(0)
    while m.engines[0].pc != 1:
        m.step()
    m.pad_in[0] = 1
    m.run(16)
    m.mem[1] = WAIT_EDGE
    m.command(0, 'resume')
    m.run(40)
    return m.engines[0].pc


def model_b05():
    """An ST puts a timed WAIT over a stalled PULL. Does T survive?"""
    m = Model()
    m.load([WAIT_TIMED, PULL, 0x08000002])
    m.load([PULL, 0x70018001, 0xF0000000], at=16)
    m.engines[1].cfg.update(entry=16)
    m.start(0)
    m.start(1)
    m.run(40)
    m.pad_in[0] = 1
    m.run(4)
    m.host_push(1, WAIT_TIMED)
    m.run(60)
    assert m.mem[1] == WAIT_TIMED and m.engines[0].pc == 2
    return m.engines[0].t


def main():
    with tempfile.TemporaryDirectory() as tmp:
        sim = os.path.join(tmp, 'sim')
        subprocess.run(['iverilog', '-g2012', '-o', sim,
                        os.path.join(HERE, 'deviations_tb.v'),
                        os.path.join(ROOT, 'formal/build/engine_block.v')],
                       check=True)

        def chip(name):
            out = subprocess.run(['vvp', '-n', sim, '+' + name], check=True,
                                 capture_output=True, text=True).stdout
            return int(out.split()[0])
        b04, b05 = (model_b04(), chip('b04')), (model_b05(), chip('b05'))
    print('B-04  PC after resume: specification %d (waits), chip %d (saw an '
          'edge that was before the fault)' % b04)
    print('B-05  T after the WAIT: specification %d (kept), chip %d (cleared)'
          % b05)
    return 0 if b04 == (1, 2) and b05 == (1, 0) else 1


if __name__ == '__main__':
    sys.exit(main())
