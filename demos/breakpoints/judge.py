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


def edids(changes, shift):
    """What sigrok's edid decoder reads on one bus: (monitor name, checksum) of
    each complete description."""
    lines = [lines >> shift & 3 for _, lines in changes]
    samples = [lines[0]] + [b for a, b in zip(lines, lines[1:]) if a != b]
    packets, out = oracle.decode('i2c', samples, 1_000_000, {'scl': 0, 'sda': 1}), []
    starts = [k for k, p in enumerate(packets) if p[2][0] == 'START'] + [len(packets)]
    for a, b in zip(starts, starts[1:]):
        if sum(p[2][0] == 'DATA READ' for p in packets[a:b]) != 128:
            continue
        notes = [d[1][0] for _, _, d in oracle.decode_stacked('edid', packets[a:b], annotations=True)]
        out.append((notes[notes.index('Monitor name') + 1],
                    next(n for n in notes if n.startswith('Checksum'))))
    return out


def verdict(checks):
    for name, ok in checks.items():
        print('%-4s %s' % ('ok' if ok else 'FAIL', name))
    return not all(checks.values())


def monitor(text, changes):
    """Nothing on the bus is this project's: Linux makes the edges, and a
    graphics card of QEMU has the monitor."""
    linux, gdb, old, new = text('linux.txt'), text('gdb.txt'), 'QEMU Monitor', 'GDB was here'
    sides = edids(changes, 0), edids(changes, 2)
    for name, side in zip(('controller side', 'monitor side'), sides):
        print('sigrok, %-16s %s' % (name + ':', ', '.join('%s, %s' % s for s in side)))
    seen = [bytes.fromhex(h) for h in re.findall(r'edid ([0-9a-f]+)', linux)]
    held = re.findall(r'held for ([\d.]+) ms.*changed', text('bench.log'))
    return verdict({
        'Linux read the old name, the new one, the old one':
        re.findall(r"the monitor is '(.*?)'", linux) == [old, new, old],
        'all three descriptions add up to 0': [len(e) for e in seen] == [128] * 3
        and not any(sum(e) & 255 for e in seen),
        'only the name and the checksum changed': len(seen) == 3 and seen[0] == seen[2]
        and {k for k in range(128) if seen[0][k] != seen[1][k]} == {*range(113, 125), 127},
        'Linux logged no bus error': 'errors in dmesg: 0' in linux,
        'GDB reported both watchpoints': 'Hardware read watchpoint 1' in gdb
        and 'Hardware read watchpoint 2' in gdb,
        'sigrok read the new name once, on the controller side only':
        [n for n, _ in sides[0]].count(new) == 1 and {n for n, _ in sides[1]} == {old}
        and len(sides[0]) == len(sides[1]),
        'sigrok found every checksum right': all('(OK)' in c for side in sides for _, c in side),
        'the bus was held and changed 13 times': len(held) == 13,
    })


def data_bytes(changes, shift):
    """Every data byte on one bus, as sigrok's i2c decoder reads it, counted as
    the bench does: (written, device, register, value). The first byte after a
    write address is the register pointer. A device at 0x5x counts it up."""
    lines = [lines >> shift & 3 for _, lines in changes]
    samples = [lines[0]] + [b for a, b in zip(lines, lines[1:]) if a != b]
    out, pointer, device, first = [], {}, None, False
    for _, _, (kind, value) in oracle.decode('i2c', samples, 1_000_000, {'scl': 0, 'sda': 1}):
        if kind.startswith('ADDRESS'):
            device, first = value, kind == 'ADDRESS WRITE'
        elif kind == 'DATA WRITE' and first:
            pointer[device], first = value, False
        elif kind.startswith('DATA'):
            out.append((kind == 'DATA WRITE', device, pointer[device], value))
            pointer[device] = pointer[device] + 1 & 0xFF
    return out


def reverse(text, changes):
    """GDB names the byte it went back to by its number. The recording says
    whether that is the write that made the value wrong."""
    linux, gdb = text('linux.txt'), text('gdb.txt')
    device, controller = data_bytes(changes, 2), data_bytes(changes, 0)
    place, wrong = (0x50, 0x20), None
    stops = [(p, int(n), w, int(a, 16), int(v)) for p, n, w, a, v in re.findall(
        r'(on the live bus|in the past), byte (\d+) of \d+: (write|read) 0x(\w+), (\d+)', gdb)]
    if len(stops) == 2 and stops[1][1] < stops[0][1] <= len(device):
        wrong = stops[0][1]
    # The truth, from the wire alone
    writes = [n for n, (w, *where, _) in enumerate(device[:wrong], 1) if w and tuple(where) == place]
    good, bad = [device[n - 1][3] for n in writes[:1]], writes[-1:]
    if wrong:
        print('sigrok, device side: byte %d reads %r from 0x%02x of device 0x%02x' % (
            wrong, chr(device[wrong - 1][3]), *reversed(place)))
        for n in writes:
            print('                     byte %d writes %r there' % (n, chr(device[n - 1][3])))
        print('GDB went back to     byte %d' % stops[1][1])
    return verdict({
        'Linux had the right limit, lost it, got it from GDB, and lost it again':
        re.findall(r'the limit is (\d+)', linux) == ['80', '21', '80', '21'],
        'Linux logged no bus error': 'errors in dmesg: 0' in linux,
        'GDB stopped on a wrong read of the limit': bool(wrong)
        and device[wrong - 1] == (False, *place, ord('2')) and stops[0][2:] == ('read', 0x500020, ord('2')),
        'sigrok saw a right value written first, then the wrong one':
        len(writes) == 2 and good == [ord('8')],
        'GDB went back to the last write of it before that read':
        len(stops) == 2 and stops[1][1:2] == tuple(bad),
        'and showed what sigrok saw there': bool(bad) and len(stops) == 2
        and stops[1][2:] == ('write', 0x500020, device[bad[0] - 1][3]) == ('write', 0x500020, ord('2')),
        'GDB saw 2 become 8 on the way back': "Old value = 50 '2'\nNew value = 56 '8'" in gdb,
        'the two sides differ in the two bytes GDB changed, and nowhere else': bool(wrong)
        and len(device) == len(controller)
        and [n for n, (d, c) in enumerate(zip(device, controller), 1) if d != c] == [wrong, wrong + 1],
    })


def patience(text, _):
    """A stop that outlasts the driver. Linux gives the transfer up and asks
    again, so the change is lost, and the bus works afterwards. What the
    interrupted read returns depends on where the retry meets the end of the
    stop: mostly the sensor's 21, sometimes a wrong value."""
    reads = [(float(b) - float(a), v) for a, b, v in
             re.findall(r'from ([\d.]+) to ([\d.]+) s: temp1_input = (.*)', text('linux.txt'))]
    took = [t for t, _ in reads]
    late = max(range(len(took)), key=took.__getitem__)
    print('the longest read took %.1f s and got %s, the others %.1f s at most' % (
        took[late], reads[late][1], sorted(took)[-2]))
    return verdict({
        'one read took longer than the stop of 2.5 s': sum(t > 2.5 for t in took) == 1,
        'GDB changed the byte': 'changed from 21 to 91' in text('bench.log'),
        'Linux never got the 91': len(reads) == 20 and '91000' not in [v for _, v in reads],
        'every other read got 21': {v for k, (_, v) in enumerate(reads) if k != late} == {'21000'},
        'Linux logged no bus error': 'errors in dmesg: 0' in text('linux.txt'),
    })


def main(folder, scene='sensor'):
    def text(name):
        return open(os.path.join(folder, name), errors='replace').read()

    changes = [tuple(map(int, line.split())) for line in text('lines.txt').splitlines()]
    if scene != 'sensor':
        return {'monitor': monitor, 'patience': patience, 'reverse': reverse}[scene](text, changes)
    controller, device = bus(changes, 0), bus(changes, 2)
    for name, (temps, eeprom) in (('controller side', controller), ('device side', device)):
        print('sigrok, %-16s sensor %s, EEPROM written %r' % (
            name + ':', ' '.join('%g' % t for t in temps[-4:]), eeprom.decode()))
    linux, gdb = text('linux.txt'), text('gdb.txt')
    held = [float(v) for v in re.findall(r'held for ([\d.]+) ms', text('bench.log'))]
    return verdict({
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
    })


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
