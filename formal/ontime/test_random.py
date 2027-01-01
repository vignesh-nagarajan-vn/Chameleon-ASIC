"""The check of the lane's queue in random_protocols.py: it accepts a frame without a gap and refuses one with a gap.

    python3 formal/ontime/test_random.py
"""

import explorer
import random_protocols
from chameleon import asm
from timing import Timing

CODE = """.program test
    lane sel 0
.wrap_target
    pull block
    out lane, 28
    out lane, 1
    nop [%d]
%s    out lane, 3
    wait 1 lane 0
.wrap
"""


def spare(delay, more='', div=4000):
    p = asm.assemble(CODE % (delay, more), 0)[0]
    conf = dict(p.config(), div=256, out_right=1, pull_bits=32, push_bits=32)
    conf = {k: v for k, v in conf.items() if k in random_protocols.checker.CONFIG}
    for k in random_protocols.checker.CONFIG:
        conf.setdefault(k, 0)
    cert, _, _ = explorer.certificate('test', list(p.words), 0, conf, random_protocols.LANES, [0] * 8)
    tm = Timing(cert)
    return random_protocols.queued(tm, *random_protocols.inside(cert, tm), div)


# A bit takes 15.625 clocks. The 29 bits last 453 clocks, and the longest of these ways takes 4 * 33 clocks and a little.
assert spare(7) > 0 and spare(31) > 0
# Three more waits of 32 slots: 4 * 129 clocks are more than 453.
assert spare(31, '    nop [31]\n' * 3) < 0
# The place that is the first of a frame is reached again in the loop: its queue is empty the first time.
CODE = """.program test
    lane sel 0
.wrap_target
    pull block
    set y, 3
again:
    out lane, 4
    nop [%d]
%s    jmp y--, again
    wait 1 lane 0
.wrap
"""
assert spare(7) > 0
assert spare(31) < 0
print('ok: a frame without a gap passes, and one with a gap does not')
