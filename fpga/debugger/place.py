# For nextpnr-xilinx: keeps where the first run put its cells, and puts them there in the second one (build.sh bit).
#
# The first run has everything but the microcontroller. So the chip gets the good places, as in fpga/acorn. In
# the second run its cells are bound before the placer starts, and the microcontroller goes around them.
# The numbers at the end of some names count the cells of a whole design, so they are left out.
import collections
import json
import os
import re

FILE = os.environ['PLACES']


def short(name):
    return re.sub(r'\d+$', '', name)


def names():
    found = collections.defaultdict(list)
    for name, cell in ctx.cells:
        found[short(name)].append((name, cell))
    out = {}
    for key, cells in found.items():
        for name, cell in cells:
            out[key if len(cells) == 1 else name] = cell
    return out


if os.environ['STEP'] == 'keep':
    json.dump({name: str(cell.bel) for name, cell in names().items()
               if str(cell.bel).startswith(('SLICE', 'RAMB'))}, open(FILE, 'w'))
    print('place.py: kept')
    os._exit(0)
bels, bound, missing = json.load(open(FILE)), 0, []
here = names()
for name, bel in bels.items():
    cell = here.get(name)
    if cell is None:
        missing.append(name)
    elif not cell.bel:
        ctx.bindBel(bel, cell, STRENGTH_STRONG)  # with STRENGTH_USER the placer 0.8.2 fails on carry chains
        bound += 1
print('place.py: %d cells bound, %d not found, such as %s' % (bound, len(missing), missing[:3]))
