"""Did it happen? Reads what GDB printed, finds the lines it names in the C
source, and lets sigrok decode both sides of the recorded bus.

    python3 judge.py BUILD_FOLDER SCENE...
"""

import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    'bus_judge', os.path.join(HERE, '..', 'breakpoints', 'judge.py'))
bus_judge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bus_judge)
data_bytes, verdict = bus_judge.data_bytes, bus_judge.verdict

EEPROM, LIMIT = 0x50, 0x20
STOP = 'Hardware read watchpoint 1: *(unsigned char *) 0xc0500020\n\nValue = '


def line(text, file='thermostat.c'):
    """The number of the one line of the source that has this text."""
    with open(os.path.join(HERE, 'fw', file)) as f:
        found = [n for n, code in enumerate(f, 1) if text in code]
    assert len(found) == 1, text
    return '%s:%d' % (file, found[0])


def stacks(gdb):
    """Each backtrace as [(function, 'file:line'), ...], innermost first."""
    out = []
    for n, function, place in re.findall(
            r'^#(\d+)\s+(?:0x\w+ in )?(\w+) \(.*?\) at (\S+)$', gdb, re.M):
        if n == '0':
            out.append([])
        if int(n) == len(out[-1]):          # not what `frame` prints
            out[-1].append((function, place))
    return out


READ = line('alarm_at = i2c_read_register(EEPROM, LIMIT)')
LOG = line('i2c_write_register(EEPROM, LOG + entries, degrees)')


def session(gdb, controller, device):
    back = re.search(r'byte (\d+) of \d+: write 0x500020, (\d+)', gdb)
    frames = stacks(gdb)
    first, second = frames[0:2] if len(frames) >= 2 else ([], [])
    # GDB counts data bytes from 1. sigrok's count of the recording has to agree
    limits = [n for n, b in enumerate(device, 1) if b[:3] == (True, EEPROM, LIMIT)]
    return {
        'GDB stopped at the first wrong limit on the wire': gdb.count(STOP) == 1
        and STOP + "21 '" in gdb,
        'the program was inside update_alarm, %s' % READ: ('update_alarm', READ) in first
        and first[-1][0] == 'main',
        'going back, it was inside log_reading, %s' % LOG: ('log_reading', LOG) in second
        and second[-1][0] == 'main',
        'with the variables of that moment: entries = 2, value = 21':
        re.search(r"^\$\d+ = 2 '", gdb, re.M) and re.search(r"^\$\d+ = 21 '", gdb, re.M),
        'sigrok finds the same byte: number %s, 21 to 0x20' % (back and back[1]):
        back and len(limits) == 2 and limits[1] == int(back[1])
        and device[limits[1] - 1][3] == int(back[2]) == 21,
        'the same bytes on both sides, but for the one that still waits in the chip':
        controller == device[:-1] and device[-1] == (False, EEPROM, LIMIT, 21),
    }


def live(gdb, controller, device):
    got = [b[3] for b in controller if b[:3] == (False, EEPROM, LIMIT)]
    sent = [b[3] for b in device if b[:3] == (False, EEPROM, LIMIT)]
    return {
        'GDB stopped at the wrong limit': STOP + "21 '" in gdb,
        'sigrok: the EEPROM sent 21 and the program got 80': sent and sent[-1] == 21
        and got[-1] == 80 and got[:-1] == sent[:-1],
        'then the processor stopped at an ordinary breakpoint':
        re.search(r'^Temporary breakpoint \d+, i2c_write_register \(device=.*72', gdb, re.M),
        'and its variable has the 80 that GDB put on the wire': re.search(r"^\$1 = 80 '", gdb, re.M),
    }


def fixed(gdb, controller, device):
    return {
        'no stop at the watchpoint in three rounds': 'Value = ' not in gdb
        and re.search(r'^Temporary breakpoint \d+, update_alarm', gdb, re.M),
        'the limit is still 80': re.search(r"^\$1 = 80 '", gdb, re.M),
        'sigrok: 0x20 was written once':
        [b[3] for b in device if b[:3] == (True, EEPROM, LIMIT)] == [80],
        'and read as 80 three times':
        [b[3] for b in device if b[:3] == (False, EEPROM, LIMIT)] == [80] * 3,
    }


def letgo(gdb, controller, device):
    frames = stacks(gdb)
    return {
        'GDB stopped for the byte': STOP + "21 '" in gdb and len(frames) == 1,
        'but the program had moved on: no %s in the call stack' % READ:
        frames and ('update_alarm', READ) not in frames[0],
    }


def main(folder, *scenes):
    failed = False
    for scene in scenes:
        def text(name):
            with open(os.path.join(folder, scene, name), errors='replace') as f:
                return f.read()
        changes = [tuple(map(int, row.split())) for row in text('lines.txt').splitlines()
                   if re.fullmatch(r'\d+ \d+', row)]
        print('\n%s' % scene)
        checks = globals()[scene](text('gdb.txt'), data_bytes(changes, 0), data_bytes(changes, 2))
        failed |= verdict({name: bool(ok) for name, ok in checks.items()})
    return failed


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
