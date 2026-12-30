"""The chip test modules named in test/Makefile.

    python scripts/chip_modules.py [--blind]    # one line, comma separated

COCOTB_TEST_MODULES holds the base suite. gates.yaml runs all of it at gate
level, one job per test, and the gds workflow the part from before the freeze. BLIND_TEST_MODULES
holds the sealed-list protocols, which run at gate level in blind.yaml. With --blind, only the second list.
DRAW_TEST_MODULES holds the protocols of the public draw (docs/draw), which run
at gate level in draw.yaml.

The second tests (test_cross_*_chip.py and test_blind_*_chip.py) are in neither list:
they run at RTL in scripts/check.sh and do not count for the score. second_gates.yaml runs
them on the netlist, in the parts that second() makes.
"""
import glob
import os
import re
import sys

MAKEFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'test', 'Makefile')


def base(text):
    return _names(text, 'COCOTB_TEST_MODULES')


def blind(text):
    return _names(text, 'BLIND_TEST_MODULES')


def draw(text):
    return _names(text, 'DRAW_TEST_MODULES')


def cross():
    return sorted(os.path.basename(p)[:-3] for kind in ('cross', 'blind') for p in glob.glob(
        os.path.join(os.path.dirname(MAKEFILE), f'test_{kind}_*_chip.py')))


# These compare with the time since the simulation began, so no other test can run before them.
ALONE = {'cross_usb_break_stops', 'cross_usb_break_rearm'}


def second(size=6):
    """The second tests in parts of at most `size`: 'module.test+test+...'."""
    out = []
    for m in cross():
        with open(os.path.join(os.path.dirname(MAKEFILE), m + '.py')) as f:
            text = f.read()
        found = re.findall(r'^@cocotb\.(?:test|parametrize)\(.*\n(?:@.*\n)*async def (\w+)\(', text, re.M)
        assert found and len(found) == len(set(found)) == len(re.findall(r'^@cocotb\.test\(', text, re.M)), m
        out += [f'{m}.{t}' for t in found if t in ALONE]
        found = [t for t in found if t not in ALONE]
        out += [f'{m}.' + '+'.join(found[k:k + size]) for k in range(0, len(found), size)]
    return out


def _names(text, var):
    line = re.search(rf'^{var}[ \t]*=[ \t]*(.*)$', text, re.M)[1]
    return [n for n in line.strip().split(',') if n]


def tests():
    """module.test of every test in the base suite that needs nothing but the
    chip. cocotb runs a test that is named even if it has skip=, so a test
    left out of long gate-level runs for its length only is in the list."""
    folder = os.path.dirname(MAKEFILE)
    with open(MAKEFILE) as f:
        names = base(f.read())
    out = []
    for m in names:
        with open(os.path.join(folder, m + '.py')) as f:
            text = f.read()
        # A test has @cocotb.test, @cocotb.parametrize or both.
        found = re.findall(r'^@cocotb\.(?:test|parametrize)\(.*\n(?:@.*\n)*async def (\w+)\(',
                           text, re.M)
        assert len(found) == len(set(found)) and \
            set(found) == set(re.findall(r'^async def (chip_\w+|board_\w+)\(dut', text, re.M)), m
        needs = re.findall(r'^@cocotb\.test\(skip=.*\bSDK\b.*\n(?:@.*\n)*async def (\w+)\(',
                           text, re.M)      # a copy of the demo board's SDK
        out += [f'{m}.{t}' for t in found if t not in needs]
    return out


if __name__ == '__main__':
    with open(MAKEFILE) as f:
        makefile = f.read()
    print(','.join(([] if '--blind' in sys.argv else base(makefile)) + blind(makefile)
                   + ([] if '--blind' in sys.argv else draw(makefile))))
