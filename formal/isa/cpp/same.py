#!/usr/bin/env python3
"""Checks net_to_c.py: its C++ and isa_step.sv, as Verilator runs it, on random inputs.

    python3 formal/isa/cpp/same.py isa_step.h [--steps N] [--seed S]

Both are pure functions, so each step is a fresh random input. Half of the
words are drawn field by field, so that no opcode is rare.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = '''#include <cstdio>
#include <cstdlib>
#include "Visa_step.h"
#include "isa_step.h"
int main(int argc, char **argv) {
  uint64_t seed = strtoull(argv[2], 0, 0) * 2 + 1, steps = strtoull(argv[1], 0, 0);
  auto draw = [&]() { seed ^= seed << 13, seed ^= seed >> 7, seed ^= seed << 17; return uint32_t(seed * 0x2545F4914F6CDD1Dull >> 32); };
  Visa_step v;
  for (uint64_t n = 0; n < steps; n++) {
    IsaInput s; IsaOutput r;
    uint32_t how = draw();
    // Small and equal values and quiet commands are the interesting cases.
    auto field = [&](uint32_t mask) { uint32_t d = draw(); return (d & 7) == 0 ? 0 : (d & 7) == 1 ? draw() & 3 & mask : draw() & mask; };
%s
    if (how & 7) s.c_start = 0, s.c_stop = 0, s.c_resume = 0, s.run = 1;
    if (how & 8) s.acc &= 0xff, s.left = 0;
    if (how & 16) s.word = (s.word & 0x003ff3ff) | (how >> 27 << 27), s.hold = (s.hold & 0x003ff3ff) | (how >> 22 & 31) << 27;
%s
    v.eval();
    isa_step(s, r);
%s
  }
  printf("same.py: %%llu random slots, no difference\\n", (unsigned long long)steps);
}
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('header')
    ap.add_argument('--steps', type=int, default=5000000)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    text = open(a.header).read()
    ports = {k: re.findall(r'uint32_t (\w+); *// (\d+)', text.split('struct Isa%s {' % k)[1].split('};')[0])
             for k in ('Input', 'Output')}
    draw = ''.join('    s.%s = field(0x%xu);\n' % (n, (1 << int(w)) - 1) for n, w in ports['Input'])
    give = ''.join('    v.%s = s.%s;\n' % (n, n) for n, _ in ports['Input'])
    test = ''.join('    if (v.%s != r.%s) { printf("same.py: %s differs for the word %%08x\\n", v.ins); return 1; }\n'
                   % (n, n, n) for n, _ in ports['Output'])
    with tempfile.TemporaryDirectory() as d:
        with open(d + '/main.cpp', 'w') as f:
            f.write(MAIN % (draw, give, test))
        subprocess.run(['cp', a.header, d + '/isa_step.h'], check=True)
        subprocess.run(['verilator', '--cc', '--exe', '--build', '-O3', '-Wno-fatal', '-Wno-lint',
                        '-CFLAGS', '-O2 -I' + d, '--Mdir', d + '/obj', '--top-module', 'isa_step',
                        HERE + '/../isa_step.sv', d + '/main.cpp'], check=True, stdout=subprocess.DEVNULL)
        return subprocess.run([d + '/obj/Visa_step', str(a.steps), str(a.seed)]).returncode


if __name__ == '__main__':
    sys.exit(main())
