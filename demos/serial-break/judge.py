"""Did it happen? Reads what both guests and GDB printed, and lets sigrok
decode the recorded line on both sides of the chip."""

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools'))
from chameleon import oracle  # noqa: E402

RATE = 115200 * 16                      # samples a second, 16 in a bit


def text(*name):
    with open(os.path.join(sys.argv[1], *name)) as f:
        return f.read()


def decode(changes, bit):
    """(bytes, bad frames) of one line. Rests are cut to 40 bit times."""
    samples, level, since, left = [1] * 64, None, 0, 0.0
    for clock, lines in changes:
        now = lines >> bit & 1
        if level is None:
            level, since = now, clock
        elif now != level:
            left += min((clock - since) * RATE / 60e6, 640)
            samples += [level] * int(left)
            left -= int(left)
            level, since = now, clock
    samples += [1] * 640
    found = oracle.decode('uart', samples, RATE, {'rx': 0}, {'baudrate': 115200, 'parity': 'none'})
    bad = [p for _, _, p in found if p[0] in ('INVALID STOPBIT', 'INVALID STARTBIT', 'BREAK')]
    return bytes(p[2][0] for _, _, p in found if p[0] == 'DATA'), len(bad)


def main():
    checks = {}
    for name in ('alone', 'gdb'):
        # The lines rest high once the chip is loaded. Before that nobody drives them.
        changes = [tuple(map(int, row.split())) for row in text(name, 'lines.txt').splitlines()]
        first = next(k for k, (_, lines) in enumerate(changes) if lines >> 4 & 15 == 15)
        sides = [decode(changes[first:], bit) for bit in (4, 5)]
        for side, (data, bad) in zip(('from the laptop', 'to the server'), sides):
            print('sigrok, %-5s %-16s %r' % (name, side + ':', data.decode('latin1')))
            checks['%s: sigrok found no bad frame %s' % (name, side)] = not bad
        sent, arrived = (data for data, _ in sides)
        linux = text(name, 'linux.txt')
        checks[name + ': the laptop sent rm -rf /data'] = \
            b'\nrm -rf /data\n' in sent and 'laptop: typed rm -rf /data' in linux
        left = re.search(r'the shell ended, /data holds: (.*)', linux)
        if name == 'alone':
            checks['alone: both sides of the chip are the same'] = sent == arrived
            checks['alone: the server lost its files'] = bool(left) and 'No such file' in left[1]
        else:
            gdb = text(name, 'gdb.txt')
            checks['gdb: the server got ls -rl /data, and the rest unchanged'] = \
                arrived == sent.replace(b'\nrm -rf', b'\nls -rl')
            checks['gdb: the server still has its files'] = \
                bool(left) and left[1] == 'orders payroll users'
            checks['gdb: the laptop sees the list of files'] = 'payroll' in linux.split('server:')[0]
            checks['gdb: GDB stopped on rm, not on readlink'] = \
                gdb.count('Hardware read watchpoint 1') == 2 and '"rm -rf /data\\n"' in gdb \
                and '"ls -rl /data\\n"' in gdb
    for name, ok in checks.items():
        print('%-4s %s' % ('ok' if ok else 'FAIL', name))
    return not all(checks.values())


if __name__ == '__main__':
    sys.exit(main())
