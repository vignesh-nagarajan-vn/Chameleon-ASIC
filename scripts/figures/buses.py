"""Three protocols at once, as testbench/ records them.

    python scripts/figures/buses.py [WIRES...]

WIRES are files of the testbench (+wires=FILE). With them, the busiest 100 us are saved
to buses.json first. Every edge and every byte comes from the record.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from art import Figure, INK, BLUE, TEAL, AMBER  # noqa: E402

DATA = Path(__file__).parent / 'buses.json'
SPAN = 6000                                 # clocks of 60 MHz
TX, RX, SCK, MOSI, MISO, CS, SCL, SDA = range(8)


def spi(changes):
    """[(first clock, last clock, text)] of the bytes on MOSI and on MISO."""
    out, bits, prev = ([], []), [], changes[0][1]
    for clock, v in changes:
        if v >> CS & 1:
            bits = []
        elif v & ~prev & 1 << SCK:
            bits.append((clock, v >> MOSI & 1, v >> MISO & 1))
            if len(bits) == 8:
                for k in (0, 1):
                    value = int(''.join(str(b[1 + k]) for b in bits), 2)
                    out[k].append((bits[0][0], clock, '%02X' % value))
                bits = []
        prev = v
    return out


def i2c(changes):
    out, bits, prev, first = [], [], changes[0][1], False
    for clock, v in changes:
        if v & prev & 1 << SCL and (v ^ prev) & 1 << SDA:
            bits, first = [], not v >> SDA & 1
        elif v & ~prev & 1 << SCL:
            bits.append((clock, v >> SDA & 1))
            if len(bits) == 9:
                value = int(''.join(str(b) for _, b in bits[:8]), 2)
                text = '0x%02X, %s' % (value >> 1, 'read' if value & 1 else 'write') if first else '%02X' % value
                out.append((bits[0][0], bits[7][0], text))
                bits, first = [], False
        prev = v
    return out


def uart(changes, pin):
    """Bytes of a UART line. The bit length is that of the shortest pulse."""
    edges = [(c, v >> pin & 1) for c, v in changes]
    edges = [b for a, b in zip(edges, edges[1:]) if a[1] != b[1]]
    if len(edges) < 6:
        return []
    bit = min(b[0] - a[0] for a, b in zip(edges, edges[1:]))
    out, free = [], 0
    for clock, level in edges:
        if level or clock < free:
            continue

        def at(place):
            return [1] + [v for c, v in edges if c <= clock + place * bit]
        out.append((clock + bit, clock + 9 * bit, '%02X' % sum(at(1.5 + n)[-1] << n for n in range(8))))
        free = clock + 9.5 * bit
    return out


def decoded(changes):
    mosi, miso = spi(changes)
    return {TX: uart(changes, TX), RX: uart(changes, RX), MOSI: mosi, MISO: miso, SDA: i2c(changes)}


def pick(paths):
    """The window in which even the quietest of the five data lines is busy for longest."""
    best = (0, 0), None
    for path in paths:
        record = [tuple(map(int, x.split())) for x in Path(path).read_text().splitlines()]
        rounds, last = [[]], 0                      # a long silence is a reset
        for c, v in record:
            if c - last > 60000 and rounds[-1]:
                rounds.append([])
            rounds[-1].append((c, v))
            last = c
        for changes in rounds:
            if len(changes) < 100:
                continue
            found = decoded(changes)
            for start in range(changes[0][0], changes[-1][0] - SPAN, 200):
                inside = [[b for b in line if start <= b[0] and b[1] <= start + SPAN] for line in found.values()]
                score = min(sum(b[1] - b[0] for b in line) for line in inside), sum(map(len, inside))
                if score > best[0]:
                    before = [x for x in changes if x[0] < start][-1:] or changes[:1]
                    lines = [(0, before[0][1])] + [(c - start, v) for c, v in changes if start <= c <= start + SPAN]
                    names = {str(k): [(a - start, b - start, t) for a, b, t in line] for k, line in zip(found, inside)}
                    best = score, dict(lines=lines, bytes=names)
    return best[1]


def draw(data):
    fig = Figure('One chip, three protocols at the same time',
                 'Recorded in testbench/   ·   RTL in simulation   ·   random bytes in both directions, 100 µs', 478)
    left, scale = 128, 652 / SPAN
    rows = (('UART', BLUE, (('TX', TX), ('RX', RX))), ('SPI', TEAL, (('CS', CS), ('SCK', SCK), ('MOSI', MOSI), ('MISO', MISO))),
            ('I²C', AMBER, (('SCL', SCL), ('SDA', SDA))))
    y = 80
    for name, color, pins in rows:
        fig.label(24, y + 17, name, color, 17, bold=True)
        for label, pin in pins:
            fig.label(left - 10, y + 16, label, size=13, anchor='end')
            level = data['lines'][0][1] >> pin & 1
            path = f'M{left} {y + 18 * (1 - level)}'
            for clock, v in data['lines'][1:]:
                if v >> pin & 1 != level:
                    level ^= 1
                    path += f'H{left + clock * scale:.1f}V{y + 18 * (1 - level)}'
            fig.line(path + 'H780', INK, 1.2)
            y += 26
            for a, b, text in data['bytes'].get(str(pin), []):
                fig.label(left + (a + b) / 2 * scale, y + 8, text, color, 13, 'middle', True)
            y += 14 if str(pin) in data['bytes'] else 4
        y += 22
    fig.label(left, y - 2, 'Four programs share one memory. Assertions check the rules of each bus on every clock.', '#46596d', 13)
    fig.save('buses')


if __name__ == '__main__':
    if len(sys.argv) > 1:
        DATA.write_text(json.dumps(pick(sys.argv[1:]), separators=(',', ':')) + '\n', newline='\n')
    draw(json.loads(DATA.read_text()))
