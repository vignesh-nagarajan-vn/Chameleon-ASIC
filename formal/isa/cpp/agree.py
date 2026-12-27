#!/usr/bin/env python3
"""The engine of the breakpoint proofs against the instruction set, with KLEE.

    python3 formal/isa/cpp/agree.py                 every opcode, all paths
    python3 formal/isa/cpp/agree.py --only 'op 4'   the jobs whose name fits
    python3 formal/isa/cpp/agree.py --faults        planted mistakes: each has to be found

agree.cpp says what is proved. Every job runs KLEE until no path is left. A job
fails if a check fails, if a path ends for any other reason than "this state is
outside the claim", or if no instruction completes in it.

Needs yosys, and KLEE 3.1 with the Clang it was built with (13): on the path, or
in KLEE, CLANGXX and LLVM_AS. README.md, "The tools", says how to get them.
"""
import argparse
import csv
import io
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, '..', '..', 'breakpoints')
KLEE = os.environ.get('KLEE', 'klee')
CLANGXX = os.environ.get('CLANGXX', 'clang++-13')
LLVM_AS = os.environ.get('LLVM_AS', 'llvm-as-13')
NAMES = ['nop', 'jmp', 'call', 'ret', 'wait', 'set', 'out', 'in', 'mov', 'pull', 'push', 'lane', 'evt', 'ld', 'st',
         '15', 'add', 'sub', 'and', 'or', 'xor', 'shl', 'shr', 'cmp'] + [str(n) for n in range(24, 32)]
REFUSED = [n for n in range(32) if NAMES[n] in ('pull', 'lane', '15') or n > 23]

# (name, text in engine.hpp, what it becomes, the job that has to find it)
FAULTS = [
    ('an unknown T taken as set', 'case 15: return flip(e.t);', 'case 15: return !e.t;', 'op 1 jmp'),
    ('X-- before the test', 'case 2: return minus_one(e.x);', 'case 2: minus_one(e.x); return flip(is_zero(e.x));', 'op 1 jmp'),
    ('a call returns to itself', 'e.stack[e.depth++] = uint16_t(next);', 'e.stack[e.depth++] = e.pc;', 'op 2 call'),
    ('the return address stays', 'e.stack[e.depth] = 0;', ';', 'op 3 ret'),
    ('an edge that is a level', '(e.before >> idx & 1) != pol', 'true', 'op 4 wait'),
    ('a timeout one tick late', 'if (!e.wait_tmo) { e.t = 1; return true; }\n      e.wait_tmo--;',
     'if (!e.wait_tmo--) { e.t = 1; e.wait_tmo = 0; return true; }\n      e.wait_tmo += e.wait_tmo == 9;', 'op 4 wait'),
    ('T not cleared by a timed wait', 'if (timed) e.t = 0, e.wait_tmo', 'if (timed) e.wait_tmo', 'op 4 wait'),
    ('SET without its mask', 'e.oe = uint8_t((e.oe & ~mask) | (w & mask));', 'e.oe = uint8_t(w & 255);', 'op 5 set'),
    ('OUT leaves the OSR', 'e.osr = p.cfg.out_right ? e.osr >> n : e.osr << n;', ';', 'op 6 out to 4'),
    ('OUT to a pin too low', 'int pin = (base + i) & 7;', 'int pin = base + i > 7 ? 7 : base + i;', 'op 6 out pins 0, 2 bits'),
    ('IN one bit short', 'e.isr = (e.isr << n) | low(v, n);', 'e.isr = (e.isr << n) | low(v, n - 1);', 'op 7 in'),
    ('MOV to Y keeps 32 bits', 'else if (dst == 3) e.y = low(v, 16);\n        else if (dst == 4)',
     'else if (dst == 3) e.y = v;\n        else if (dst == 4)', 'op 8 mov to 3'),
    ('PUSH keeps the ISR', 'e.isr = word(0);\n        break;\n      case 12', 'break;\n      case 12', 'op 10 push'),
    ('EVT sets for clear', 'e.flags &= uint8_t(~mask)', 'e.flags |= uint8_t(mask)', 'op 12 evt'),
    ('an illegal LD that runs', 'if (base == 3 || reg == 7 || (op == 13 && reg == 6)) throw', 'if (false) throw', 'op 13 ld 0'),
    ('LD without its base', '& 1023;\n          if (op == 13) e.loaded', '* 0 + addr;\n          if (op == 13) e.loaded', 'op 13 ld 0'),
    ('a store loses its unknown bits', 'w.u |= ~p.keep[s];', 'w.u &= p.keep[s];', 'op 14 st 0'),
    ('ST of Y and X swapped', '(e.y << 16) | e.x', '(e.x << 16) | e.y', 'op 14 st 2'),
    ('a carry that is always known', '>> 16) : 2;', '>> 16) : 0;', 'op 16 add'),
    ('SUB borrows on equal', ': (a.v | a.u) < b.v ? 0', ': (a.v | a.u) <= b.v ? 0', 'op 17 sub'),
    ('XOR as OR', 'case 20: r = a ^ b;', 'case 20: r = a | b;', 'op 20 xor'),
    ('SHR carry from the wrong bit', 'op == 21 ? 16 - s : s - 1', 'op == 21 ? 16 - s : s & 15', 'op 22 shr'),
    ('CMP writes X', 'if (op != 23) dst = r;', 'dst = r;', 'op 23 cmp'),
    ('the delay one tick short', 'e.delay = uint8_t(w >> 22 & 31)', 'e.delay = uint8_t((w >> 22 & 31) ? (w >> 22 & 31) - 1 : 0)', 'op 0 nop'),
    ('the last address wraps to 1', 'e.pc == 1023 ? 0 : e.pc + 1', 'e.pc == 1023 ? 1 : e.pc + 1', 'op 0 nop'),
    ('a mark that stays in the ISR', 'e.isr = forget(e.isr), ', '', 'op 8 mov to 4'),
    ('dead Z becomes 0', 'if (dead & 16) e.z = 2;', 'if (dead & 16) e.z = 0;', 'dead values'),
]


def jobs():
    """(name, compiler flags, the least number of paths that have to reach the end)"""
    # One path is a slot in which a delay runs. The others are instructions.
    out = [('op %d %s' % (n, NAMES[n]), ['-DOP=%d' % n], 1 if n in REFUSED else 2) for n in range(32) if n not in (6, 8, 13, 14)]
    # OUT, destination by destination. The last three are refused, and only the delay is left.
    out += [('op 6 out to %d' % n, ['-DOP=6', '-DTO=%d' % n], 1 if n > 4 else 2) for n in range(2, 8)]
    out += [('op 8 mov to %d' % n, ['-DOP=8', '-DTO=%d' % n], 2 if n in (2, 3, 4, 5, 7) else 1) for n in range(16)]
    out += [('op %d %s %d' % (op, NAMES[op], n), ['-DOP=%d' % op, '-DTO=%d' % n], 1 if n > 5 else 2)
            for op in (13, 14) for n in range(8)]
    # OUT to the pins (0) and to their drivers (1). It tries both levels of every unknown bit.
    out += [('op 6 out pins %d, %d bits' % (d, n), ['-DOP=6', '-DPINS=%d' % d, '-DCOUNT=%d' % n], 1)
            for d in (0, 1) for n in range(1, 8)]
    out += [('op 6 out pins %d, 8 to 32, %s' % (d, 'left right'.split()[r]),
             ['-DOP=6', '-DPINS=%d' % d, '-DCOUNT=0', '-DRIGHT=%d' % r], 1) for d in (0, 1) for r in (0, 1)]
    out += [('no pair missing, op %d' % n, ['-DOP=%d' % n, '-DMISSING'], 1) for n in (0, 4, 13, 14)]
    out.append(('the beginning', ['-DOP=0', '-DBEGIN'], 1))
    return out + [('dead values', ['-DOP=0', '-DFORGET', '-O3', '-funroll-loops'], 1)]


def include():
    """KLEE's headers: beside the program, also when it is a link."""
    real = subprocess.run(['which', KLEE], capture_output=True, text=True, check=True).stdout.strip()
    return os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(real))), 'include')


def run(job, folder, engine, limit, extra=()):              # extra: options for KLEE
    name, flags, least = job
    work = tempfile.mkdtemp(dir=folder)
    ll, bc, out = work + '/a.ll', work + '/a.bc', work + '/out'
    flat = [] if '-funroll-loops' in flags else ['-fno-unroll-loops']
    subprocess.run([CLANGXX, '-std=c++17', '-emit-llvm', '-S', '-O2', '-fno-vectorize', '-fno-slp-vectorize',
                    *flat, '-gline-tables-only', '-fsanitize=shift,bounds', '-fsanitize-trap=shift,bounds',
                    '-nostdinc++', '-I' + HERE + '/lib', '-I' + folder, '-I' + include(), '-I' + engine, *flags,
                    HERE + '/agree.cpp', '-o', ll], check=True)
    # KLEE has no "freeze". It gives an undefined value some value; KLEE's values always have one.
    with open(ll) as f:
        text = re.sub(r'= freeze (i\d+) (\S+?)(?=,|\s)', r'= add \1 \2, 0', f.read())
    with open(ll, 'w') as f:
        f.write(text)
    subprocess.run([LLVM_AS, ll, '-o', bc], check=True)
    began = time.time()
    log = subprocess.run([KLEE, '--optimize=false', '--write-no-tests', '--search=dfs', '--simplify-sym-indices', '--use-forked-solver=false',
                          '--check-overshift=false', '--max-time=%ds' % limit, '--output-dir=' + out, *extra, bc],
                         capture_output=True, text=True).stderr
    errors = re.findall(r'KLEE: ERROR: (?:\S*/)?(\S+?:\d+: .*)', log)
    if errors:
        # Anything but a check that fails is a fault of this setup, and not an answer.
        return name, 'REFUTED' if 'ASSERTION FAIL' in errors[0] else 'ERROR', 0, time.time() - began, errors[0]
    text = subprocess.run([os.path.join(os.path.dirname(KLEE), 'klee-stats'), '--print-all', '--table-format=csv', out],
                          capture_output=True, text=True).stdout
    ends = {k: int(v) for k, v in next(csv.DictReader(io.StringIO(text))).items() if k.startswith('Term') and k != 'TermExit'}
    done = int(re.search(r'completed paths = (\d+)', log)[1])
    # TermEarlyUser: klee_silent_exit, where agree.cpp leaves a path that is outside the claim.
    other = {k: v for k, v in ends.items() if v and k != 'TermEarlyUser'}
    if other or 'HaltTimer' in log or 'timed out' in log:
        return name, 'OPEN', done, time.time() - began, str(other or 'out of time')
    if done < least:
        return name, 'EMPTY', done, time.time() - began, 'no path reaches the end'
    return name, 'proved', done, time.time() - began, '%d paths outside the claim' % ends['TermEarlyUser']


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--only', default='')
    ap.add_argument('--faults', action='store_true')
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 1)
    ap.add_argument('--limit', type=int, default=7200, help='seconds for one job')
    a = ap.parse_args()
    bad = 0
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(a.jobs) as pool:
        subprocess.run([sys.executable, HERE + '/net_to_c.py', folder + '/isa_step.h'], check=True)
        todo = jobs()
        if not a.faults:
            todo = [j for j in todo if re.search(a.only, j[0])]
            for name, verdict, paths, seconds, why in pool.map(lambda j: run(j, folder, ENGINE, a.limit), todo):
                bad += verdict != 'proved'
                print('%-30s %-8s %5d paths %5.0f s  %s' % (name, verdict, paths, seconds, why), flush=True)
            print('agree.py: %d jobs, %d not proved' % (len(todo), bad))
            return bad > 0
        by_name = {j[0]: j for j in todo}

        def fault(k):
            what, old, new, job = FAULTS[k]
            engine = os.path.join(folder, 'fault%d' % k)
            os.mkdir(engine)
            with open(ENGINE + '/engine.hpp') as f:
                text = f.read()
            assert text.count(old) == 1, 'the fault "%s" does not fit engine.hpp any more' % what
            with open(engine + '/engine.hpp', 'w') as f:
                f.write(text.replace(old, new))
            with open(ENGINE + '/bits.hpp') as f, open(engine + '/bits.hpp', 'w') as g:
                g.write(f.read())
            return what, run(by_name[job], folder, engine, a.limit, ['--exit-on-error'])
        faults = [k for k in range(len(FAULTS)) if re.search(a.only, FAULTS[k][3])]
        for what, (name, verdict, _, seconds, why) in pool.map(fault, faults):
            bad += verdict != 'REFUTED'
            print('%-34s %-24s %-8s %4.0f s  %s' % (what, name, verdict, seconds, why[:60]), flush=True)
        print('agree.py: %d planted faults, %d not found' % (len(faults), bad))
        return bad > 0


if __name__ == '__main__':
    sys.exit(main())
