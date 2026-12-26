#!/usr/bin/env python3
"""Planted faults: the proof in isa.sby must reject single changes.

    python3 formal/isa/faults.py [--count N] [--seed S] [--jobs J] [--write]

Changes one operator in formal/build/engine_block.v at a time, with the same
list of changes as scripts/mutate.py, or inverts the value that one register
gets at reset, and gives the result to the proof. For each change it names the
task that rejects it: "base", or the step_ task of the class in the
counterexample. A counterexample with class k is one of task k, because that
task differs from the unsplit step only by assuming class k. One in twenty
changes is to a reset value. --write puts the table into faults.md.
Needs sby, yosys and boolector.

It ends with 1 if a change gets no answer, or is not rejected and not in NO_CHANGE.
"""
import argparse
import os
import random
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
BLOCK = os.path.join(ROOT, 'formal', 'build', 'engine_block.v')
sys.path[:0] = [HERE, os.path.join(ROOT, 'scripts')]
import mutate  # noqa: E402
import open_block  # noqa: E402

# Changes that no program can see. For each of them the proof goes through on
# the changed block, so the changed block does what the reference says too.
ONE_BIT = 'the register is one bit wide, so + 1 and - 1 are the same'
NO_CHANGE = {
    '_3455': ONE_BIT, '_3461': ONE_BIT, '_3471': ONE_BIT, '_3477': ONE_BIT,
    '_954': 'the decoder\'s "illegal" bit. After reset no engine runs, and the '
            'next clock writes it again before anyone reads it'}
CLASSES = ['step_none', 'step_alu', 'step_flow', 'step_move', 'step_out',
           'step_in', 'step_wait', 'step_evt', 'step_mem', 'step_lane',
           'step_illegal']
STEP = '''read -formal engine_open.v
verilog_defines -DB04 -DB05 -D%s
read -formal -sv isa_step.sv isa_ref.sv isa_proof.sv
prep -top isa_proof
async2sync
'''


def sby(work, name, define):
    with open(os.path.join(work, name + '.sby'), 'w') as f:
        f.write('[options]\nmode bmc\ndepth 2\n[engines]\nsmtbmc boolector\n'
                '[script]\n' + STEP % define + '[files]\nengine_open.v\n'
                + ''.join('%s/%s\n' % (HERE, v) for v in
                          ('isa_step.sv', 'isa_ref.sv', 'isa_proof.sv')))
    out = subprocess.run(['sby', '-f', name + '.sby'], cwd=work,
                         capture_output=True, text=True).stdout
    m = re.search(r'DONE \((\w+)', out)
    return m[1] if m else 'ERROR'


def first_values(vcd, names):
    """Values of some top-level signals in the first state of a trace."""
    code, depth, got = {}, 0, {}
    for line in open(vcd):
        w = line.split()
        if line.startswith('$scope'):
            depth += 1
        elif line.startswith('$upscope'):
            depth -= 1
        elif line.startswith('$var') and depth == 1 and w[4] in names:
            code[w[3]] = w[4]
        elif line.startswith('#') and got:
            break
        elif w and w[-1] in code and line[0] == 'b':
            got[code[w[-1]]] = int(w[0][1:].replace('x', '0'), 2)
        elif w and line[0] in '01' and w[0][1:] in code:
            got[code[w[0][1:]]] = int(line[0])
    return got


def resets(lines):
    """The value each register gets at reset: the first <= after "if (_n)"."""
    return [(i, 'reset') for i in range(1, len(lines))
            if '<=' in lines[i] and re.match(r'\s*if \(_\d+\)$', lines[i - 1])]


def change(lines, cand):
    if len(cand) > 2:
        return mutate.apply(lines, cand)
    i = cand[0]
    reg, value = re.match(r'\s*(\w+) <= (\w+);', lines[i]).groups()
    changed = list(lines)
    changed[i] = lines[i].replace('<= ' + value, '<= ~' + value)
    return changed, '%s: reset to `%s` -> `~%s`' % (reg, value, value)


def judge(lines, cand):
    changed, text = change(lines, cand)
    with tempfile.TemporaryDirectory() as work:
        opened, _, _ = open_block.open_block(''.join(changed), ''.join(lines))
        with open(os.path.join(work, 'engine_open.v'), 'w') as f:
            f.write(opened)
        rc = sby(work, 'base', 'BASE')
        if rc == 'FAIL':
            return text, 'base', 'the state after reset differs'
        rc = sby(work, 'step', 'STEP')
        if rc != 'FAIL':
            return text, {'PASS': 'NOT REJECTED'}.get(rc, rc), ''
        got = first_values(os.path.join(work, 'step/engine_0/trace.vcd'),
                           ('class_', 'ins'))
        return (text, CLASSES[got['class_']],
                'word `%08x`' % got['ins'] if got['class_'] else '')


def write(rows, args):
    out = ['# Faults Planted in the Engine Block', '',
           'Written by `python3 formal/isa/faults.py --count %d --seed %d --write`.'
           % (args.count, args.seed),
           'Each row is one change to the generated Verilog of the frozen engine block, and',
           'the task of `isa.sby` that rejects it. The word is the instruction in the',
           'counterexample. "step_none" is a clock without an instruction in the slot.', '',
           '**%d of %d changes are rejected.** The others change nothing that a program can'
           % (sum(r[1] in CLASSES + ['base'] for r in rows), len(rows)),
           'see, and come first in the table.', '',
           '| Task | Rejects |', '|---|---|']
    names = ['base'] + CLASSES
    out += ['| `%s` | %d |' % (n, sum(r[1] == n for r in rows)) for n in names]
    out += ['', '| Change | Rejected by | Counterexample |', '|---|---|---|']
    order = {n: k for k, n in enumerate(names)}
    # A | ends a table cell, also inside a code span.
    out += ['| %s | %s | %s |' % (text.replace('|', '\\|'),
                                  '`%s`' % task if task in order else '**%s**' % task.lower(),
                                  why or NO_CHANGE.get(text.split(':')[0], '') if task not in order else why)
            for text, task, why in sorted(rows, key=lambda r: order.get(r[1], -1))]
    with open(os.path.join(HERE, 'faults.md'), 'w') as f:
        f.write('\n'.join(out) + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--count', type=int, default=48)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=os.cpu_count())
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args()
    lines = open(BLOCK).readlines()
    rng = random.Random(args.seed)
    few = max(1, args.count // 20)
    picked = rng.sample(resets(lines), few)
    picked += rng.sample(mutate.candidates(lines), args.count - few)
    rows = []
    with ThreadPoolExecutor(args.jobs) as pool:
        for k, row in enumerate(pool.map(lambda c: judge(lines, c), picked), 1):
            rows.append(row)
            print('%3d  %-14s %s  %s' % (k, row[1], row[0], row[2]), flush=True)
    missed = [r for r in rows if r[1] == 'NOT REJECTED']
    broken = [r for r in rows if r[1] in ('ERROR', 'UNKNOWN', 'TIMEOUT')]
    print('%d changes, %d rejected, %d not rejected, %d without an answer'
          % (len(rows), len(rows) - len(missed) - len(broken), len(missed),
             len(broken)))
    if args.write:
        write(rows, args)
    return bool(broken or [r for r in missed if r[0].split(':')[0] not in NO_CHANGE])


if __name__ == '__main__':
    sys.exit(main())
