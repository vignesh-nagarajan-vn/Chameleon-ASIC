"""Did it happen? Reads what Linux and GDB printed, and lets sigrok decode the
recorded cables on both sides of the chip."""

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools'))
from chameleon import oracle  # noqa: E402

RATE = 1.5e6 * 8                        # samples a second, 8 in a bit
STEP = 60e6 / RATE
ENTER = bytes([0, 0, 0x28, 0, 0, 0, 0, 0])
CTRL_C = bytes([1, 0, 6, 0, 0, 0, 0, 0])


def text(*name):
    with open(os.path.join(sys.argv[1], *name)) as f:
        return f.read()


def packets(changes, shift, start):
    """One cable's packets from the last rest before clock `start`, as sigrok
    sees them: D- is the lower line. Rests and resets are cut to 40 bit times."""
    changes = [(clock, lines) for (clock, lines), (_, before) in zip(changes[1:], changes)
               if (lines ^ before) >> shift & 3]
    first = max(k for k, ((clock, _), (then, lines)) in enumerate(zip(changes[1:], changes), 1)
                if clock < start and clock - then > 400 and lines >> shift & 3 == 1)
    samples, level, since, left = [2] * 64, 1, changes[first][0], 0.0
    for clock, lines in changes[first:]:
        now = lines >> shift & 3
        if now != level:
            left += min((clock - since) / STEP, 320)
            samples += [level >> 1 | (level & 1) << 1] * int(left)
            left -= int(left)
            level, since = now, clock
    samples += [2] * 320
    line = oracle.decode('usb_signalling', samples, RATE, {'dp': 0, 'dm': 1},
                         {'signalling': 'low-speed'})
    found = oracle.decode_stacked('usb_packet', line, {'signalling': 'low-speed'})
    return [p for _, _, p in found]


def reports(found):
    """(reports that were acknowledged, NAKs) of endpoint 1, and bad packets."""
    out, naks, endpoint, data = [], 0, None, None
    bad = sum('ERROR' in p[0] for p in found)
    for kind, body in (p for p in found if p[0] == 'PACKET'):
        if body[0] == 'TOKEN':
            endpoint, data = (body[2][3] if body[1] == 'IN' else None), None
        elif endpoint == 1 and body[0] == 'DATA':
            data = bytes(body[2][2])
        elif endpoint == 1 and body[1] == 'NAK':
            naks += 1
        elif endpoint == 1 and body[1] == 'ACK' and data is not None:
            out.append(data)
    return out, naks, bad


def main():
    checks = {}
    for name in ('alone', 'gdb'):
        changes = [tuple(map(int, row.split())) for row in text(name, 'lines.txt').splitlines()]
        # Only the typing: what comes before is the load and the enumeration.
        typing = int(re.search(r'and Enter, at clock (\d+)', text(name, 'bench.log'))[1])
        (pc, naks, bad_up), (keyboard, _, bad_down) = (
            reports(packets(changes, shift, typing)) for shift in (0, 2))
        print('sigrok, %-5s the keyboard sends %d reports, the computer gets %d and %d NAKs'
              % (name, len(keyboard), len(pc), naks))
        checks[name + ': sigrok found no bad packet on either cable'] = not bad_up + bad_down
        linux = text(name, 'linux.txt')
        checks[name + ': Linux sees the keyboard and not the chip'] = \
            "'Bench Low-speed keyboard' at 1.5 Mb/s, driver usbhid" in linux
        checks[name + ': the keyboard sent Enter'] = keyboard.count(ENTER) == 1
        holds = linux.rsplit('/data holds: ', 1)[-1].strip()
        if name == 'alone':
            checks['alone: the computer got the same reports'] = pc == keyboard
            checks['alone: the files are gone'] = 'No such file' in holds
        else:
            changed = [CTRL_C if r == ENTER else r for r in keyboard]
            checks['gdb: the computer got Ctrl+C for Enter, and the rest unchanged'] = pc == changed
            checks['gdb: the files are still there'] = holds == 'orders payroll users'
            checks['gdb: Linux shows ^C behind the command'] = '# rm -rf /data^C' in linux
            gdb = text(name, 'gdb.txt')
            checks['gdb: GDB stopped once, on Enter'] = \
                gdb.count('Hardware read watchpoint 1') == 2 and "Value = 40 '('" in gdb
            log = text(name, 'bench.log')
            quiet = float(re.search(r'quiet time .*: ([\d.]+) ms', log)[1])
            checks['gdb: the keyboard was never left alone for 3 ms, when it would sleep'] = quiet < 3
    for name, ok in checks.items():
        print('%-4s %s' % ('ok' if ok else 'FAIL', name))
    return not all(checks.values())


if __name__ == '__main__':
    sys.exit(main())
