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
sys.path.insert(0, HERE)
import export  # noqa: E402

data_bytes, verdict, oracle = bus_judge.data_bytes, bus_judge.verdict, bus_judge.oracle

EEPROM, LIMIT = 0x50, 0x20
STOP = 'Hardware read watchpoint 1: *(unsigned char *) 0xc0500020\n\nValue = '


def line(text, file='thermostat.c', folder='fw'):
    """The number of the one line of the source that has this text."""
    with open(os.path.join(HERE, folder, file)) as f:
        found = [n for n, code in enumerate(f, 1) if text in code]
    assert len(found) == 1, text
    return '%s:%d' % (file, found[0])


def stacks(gdb):
    """Each backtrace as [(function, 'file:line'), ...], innermost first."""
    out = []
    for n, function, place in re.findall(
            r'^#(\d+)\s+(?:0x\w+ in )?(\w+) \(.*\) at (\S+)$', gdb, re.M):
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


# The same on Zephyr's driver ------------------------------------------------
KEPT, PAGE = 0x18, 8
Z_READ = line('i2c_reg_read_byte(bus, EEPROM, LIMIT', folder='zephyr')
Z_SAVE = line('i2c_burst_write(bus, EEPROM, READING', folder='zephyr')
DRIVER = 'drivers/i2c/i2c_bitbang.c:'


def in_driver(frames):
    """Zephyr's functions in a call stack, innermost first."""
    return [function for function, place in frames if place.startswith(DRIVER)]


def reads_a_bit(frames):
    """The driver reads a byte and waits for the clock. The wait has inlined lines
    of kernel.h. If the halt lands on one, GDB shows i2c_set_scl with that file."""
    names = [function for function, _ in frames]
    return in_driver(frames)[-3:] == ['i2c_read_bit', 'i2c_read_byte', 'i2c_bitbang_transfer'] \
        and names[:names.index('i2c_read_bit')][-1:] == ['i2c_set_scl']


def page_writes(changes):
    """What sigrok's eeprom24xx decoder says about the EEPROM's side."""
    lines = [lines >> 2 & 3 for _, lines in changes]
    samples = [lines[0]] + [b for a, b in zip(lines, lines[1:]) if a != b]
    packets = oracle.decode('i2c', samples, 1_000_000, {'scl': 0, 'sda': 1})
    notes = oracle.decode_stacked('eeprom24xx', packets, {'chip': 'siemens_slx_24c02'}, annotations=True)
    return [d[1][0] for _, _, d in notes if 'Page write' in d[1][0]]


def zephyr(gdb, controller, device, changes):
    back = re.search(r'byte (\d+) of \d+: write 0x500018, (\d+)', gdb)
    frames = stacks(gdb)
    first, second = frames if len(frames) == 2 else ([], [])
    # sigrok counts the address up. The data sheet says that a write stays in its page
    saved = [(n, b[2], b[3]) for n, b in enumerate(device, 1) if b[:2] == (True, EEPROM)][1:]
    start = saved[0][1] if saved else 0
    stored = {start & -PAGE | (start + k) % PAGE: (n, value) for k, (n, _, value) in enumerate(saved)}
    return {
        'GDB stopped at the first wrong limit on the wire': gdb.count('\nValue = ') == 1
        and "\nValue = 21 '" in gdb,
        'the program was inside update_alarm, %s' % Z_READ: ('update_alarm', Z_READ) in first
        and first[-1][0] == 'main',
        "through Zephyr's i2c_bitbang_transfer, i2c_read_byte, i2c_read_bit, i2c_set_scl":
        reads_a_bit(first),
        'going back, it was inside save_reading, %s' % Z_SAVE: ('save_reading', Z_SAVE) in second
        and second[-1][0] == 'main',
        "through Zephyr's i2c_bitbang_transfer, i2c_write_byte":
        in_driver(second)[-2:] == ['i2c_write_byte', 'i2c_bitbang_transfer'],
        'with the four values of that moment, and 21 is the last': '= {25, 9, 41, 21}' in gdb
        and re.search(r'^\$\d+ = 21$', gdb, re.M),
        'sigrok finds the same byte: number %s, 21, the fourth from 0x%02x' % (back and back[1], start):
        back and stored.get(KEPT) == (int(back[1]), int(back[2])) and int(back[2]) == 21
        and page_writes(changes)[0] == 'Page write (addr=1D, 4 bytes): 19 09 29 15',
        'and warns: page write crossed page boundary from page 3 to 4':
        page_writes(changes)[1:] == ['Warning: Page write crossed page boundary from page 3 to 4!'],
        'the same bytes on both sides, but for the one that still waits in the chip':
        controller == device[:-1] and device[-1] == (False, EEPROM, KEPT, 21),
    }


def zephyr_fixed(gdb, controller, device, changes):
    return {
        'no stop at the watchpoint in three rounds': 'Value = ' not in gdb
        and re.search(r'^Temporary breakpoint \d+, update_alarm', gdb, re.M),
        'the limit is still 80': re.search(r"^\$1 = 80 '", gdb, re.M),
        'sigrok: the EEPROM was sent the limit once and four readings of 4 bytes':
        [b[2] for b in device if b[:2] == (True, EEPROM)] == [KEPT] + [0x20, 0x21, 0x22, 0x23] * 4,
        'and warns of none of them': [w[:21] for w in page_writes(changes)] == ['Page write (addr=20, '] * 4,
        'and the limit was read as 80 three times':
        [b[3] for b in device if b[:3] == (False, EEPROM, KEPT)] == [80] * 3,
    }


def zephyr_letgo(gdb, controller, device, changes):
    frames = stacks(gdb)
    # The chip holds the next byte, so the program is in a later call
    sent = re.search(r'i2c_write_byte \(.*byte=(\d+)', gdb)
    return {
        'GDB stopped for the byte': "New value = 21 '" in gdb and len(frames) == 1
        and frames[0][-1][0] == 'main',
        'but the program had moved on: the call that sends 21 is not in the call stack':
        not (sent and sent[1] == '21'),
    }


# The recording for the website ----------------------------------------------
LINES = [('main', 'i2c_reg_write_byte(bus, EEPROM, LIMIT, 80)'),
         ('main', 'i2c_reg_read_byte(bus, SENSOR, TEMPERATURE'),
         *[('save_reading', 'i2c_burst_write(bus, EEPROM, READING')] * 4,
         ('update_alarm', 'i2c_reg_read_byte(bus, EEPROM, LIMIT')]


def recording(folder, scene, back):
    """GDB at every byte, against the lines above, and against the website."""
    name = {v: k for k, v in export.RUNS.items()}[scene]
    run = export.collect(os.path.join(folder, scene))       # stops if sigrok and GDB disagree
    named = [next((f, '%s:%d' % (path, n)) for f, path, n, whose in at['stack'] if whose == 'program')
             for at in run['places']]
    difference = export.compare(folder, name)
    return {
        'GDB names the right line for each of the %d bytes' % len(named):
        named == [(f, line(text, folder='zephyr')) for f, text in LINES],
        'reverse-continue goes back to byte %d' % back: run['who'] == back,
        'the website shows this%s' % (', but ' + difference if difference else ''): not difference,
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
        if scene.startswith('export'):
            checks = recording(folder, scene, 6 if scene == 'export' else 1)
            failed |= verdict({name: bool(ok) for name, ok in checks.items()})
            continue
        more = (changes,) if scene.startswith('zephyr') else ()
        checks = globals()[scene.replace('-', '_')](
            text('gdb.txt'), data_bytes(changes, 0), data_bytes(changes, 2), *more)
        failed |= verdict({name: bool(ok) for name, ok in checks.items()})
    return failed


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
