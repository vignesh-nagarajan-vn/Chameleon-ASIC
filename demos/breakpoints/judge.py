"""Did it happen? Reads what GDB and Linux printed, and lets sigrok decode the
recorded lines of both buses. sigrok's lm75 decoder knows the sensor."""

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools'))
from chameleon import oracle  # noqa: E402


def bus(changes, shift):
    """(temperatures, EEPROM writes as {address: byte}) of one bus. The
    decoders work on edges, so one sample per change is enough."""
    lines = [lines >> shift & 3 for _, lines in changes]
    samples = [lines[0]] + [b for a, b in zip(lines, lines[1:]) if a != b]
    transfers = []
    for packet in oracle.decode('i2c', samples, 1_000_000, {'scl': 0, 'sda': 1}):
        if packet[2][0] == 'START':
            transfers.append([])
        if transfers:
            transfers[-1].append(packet)

    def to(device):
        return [t for t in transfers
                if any(p[0].startswith('ADDRESS') and p[1] == device for _, _, p in t)]

    # sigrok's lm75 decoder does not know the register pointer: it takes every
    # data byte for a temperature. So it gets the read half of the transfers
    # that set the pointer to 0. It prints Celsius and Kelvin.
    reads = []
    for t in to(0x48):
        kinds = [p[0] for _, _, p in t]
        if [p[1] for _, _, p in t if p[0] == 'DATA WRITE'] == [0] and 'START REPEAT' in kinds:
            s, e, _ = t[kinds.index('START REPEAT')]
            reads += [(s, e, ['START', None])] + t[kinds.index('START REPEAT') + 1:]
    notes = oracle.decode_stacked('lm75', reads, annotations=True)
    temps = [float(m[1]) for _, _, d in notes
             for m in [re.match(r'Temperature: ([\d.-]+) °C', d[1][0])] if m]
    written = {}
    for t in to(0x50):
        data = [p[1] for _, _, p in t if p[0] == 'DATA WRITE']
        written.update((data[0] + i, b) for i, b in enumerate(data[1:]))
    return temps, bytes(written[a] for a in sorted(written))


def main(folder):
    def text(name):
        return open(os.path.join(folder, name)).read()

    changes = [tuple(map(int, line.split())) for line in text('lines.txt').splitlines()]
    controller, device = bus(changes, 0), bus(changes, 2)
    for name, (temps, eeprom) in (('controller side', controller), ('device side', device)):
        print('sigrok, %-16s sensor %s, EEPROM written %r' % (
            name + ':', ' '.join('%g' % t for t in temps[-4:]), eeprom.decode()))
    linux, gdb = text('linux.txt'), text('gdb.txt')
    held = [float(v) for v in re.findall(r'held for ([\d.]+) ms', text('bench.log'))]
    checks = {
        'Linux read 21, then 91, then 21 degrees': re.findall(r'temp1_input = (\d+)', linux)
        == ['21000', '91000', '21000'],
        'Linux read back temp=91 from the EEPROM': "EEPROM says 'temp=91'" in linux,
        'Linux logged no bus error': 'errors in dmesg: 0' in linux,
        'GDB reported both watchpoints': 'Hardware read watchpoint 1' in gdb
        and 'Hardware watchpoint 2' in gdb and '$1 = 21' in gdb,
        'sigrok saw 91 on the controller side only': controller[0].count(91.0) == 1
        and set(device[0]) == {21.0} and len(controller[0]) == len(device[0]),
        'sigrok saw temp=21 leave and temp=91 arrive': controller[1] == b'temp=21'
        and device[1] == b'temp=91',
        'the bus was held at least twice': len(held) >= 2,
    }
    for name, ok in checks.items():
        print('%-4s %s' % ('ok' if ok else 'FAIL', name))
    return not all(checks.values())


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
