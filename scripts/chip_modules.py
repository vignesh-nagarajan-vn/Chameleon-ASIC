"""The chip test modules named in test/Makefile.

    python scripts/chip_modules.py [--blind]    # one line, comma separated

COCOTB_TEST_MODULES holds the base suite, which also runs at gate level in
the gds workflow and, one job per test, in gates.yaml. BLIND_TEST_MODULES holds the sealed-list protocols, which
run at gate level in blind.yaml. With --blind, only the second list.
"""
import os
import re
import sys

MAKEFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'test', 'Makefile')


def base(text):
    return _names(text, 'COCOTB_TEST_MODULES')


def blind(text):
    return _names(text, 'BLIND_TEST_MODULES')


def _names(text, var):
    line = re.search(rf'^{var}[ \t]*=[ \t]*(.*)$', text, re.M)[1]
    return [n for n in line.strip().split(',') if n]


def tests():
    """module.test of every test in the base suite."""
    folder = os.path.dirname(MAKEFILE)
    with open(MAKEFILE) as f:
        names = base(f.read())
    out = []
    for m in names:
        with open(os.path.join(folder, m + '.py')) as f:
            text = f.read()
        found = re.findall(r'^@cocotb\.test.*\nasync def (\w+)\(', text, re.M)
        assert len(found) == text.count('@cocotb.test'), m
        out += [f'{m}.{t}' for t in found]
    return out


if __name__ == '__main__':
    with open(MAKEFILE) as f:
        makefile = f.read()
    print(','.join(([] if '--blind' in sys.argv else base(makefile)) + blind(makefile)))
