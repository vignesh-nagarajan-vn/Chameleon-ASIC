#!/usr/bin/env python3
"""Draws breakpoint.svg from a recording: the byte that was changed, on both sides of the chip.

    node board/run.mjs --flash flash.bin --header behind --wires wires.txt      # paste examples/stopbus.py, go(91)
    python3 board/picture.py wires.txt
"""
import sys
from pathlib import Path

INK, SOFT, GRID, BLUE, RED = '#172d46', '#5b6b7c', '#dfe5ec', '#2f6db5', '#bd3a10'
ROWS = [('Thermometer', 'SCL', 2, 130), ('', 'SDA', 3, 180), ('MicroPython', 'SCL', 0, 270), ('', 'SDA', 1, 320)]
LEFT, CUT, GO, RIGHT = 190, 440, 540, 930


def read(path):
    rows = [tuple(map(float, line.split())) for line in Path(path).read_text(encoding='utf-8').splitlines()]
    rows = [(t / 1000, int(levels)) for t, levels in rows]                              # microseconds
    idle = next(k for k, (_, levels) in enumerate(rows) if levels & 3 == 3)
    k = max(range(idle, len(rows) - 1), key=lambda k: (not rows[k][1] & 1) * (rows[k + 1][0] - rows[k][0]))
    return rows, k                                          # and where the longest hold begins


def rises(rows, first, pin):
    """The level of SDA (pin + 1) at the next eight rising edges of SCL, and the times"""
    out = [(t, levels >> pin + 1 & 1) for (_, before), (t, levels) in zip(rows[first:], rows[first + 1:])
           if levels >> pin & 1 and not before >> pin & 1]
    return out[:8]


def picture(rows, hold):
    held = (rows[hold + 1][0] - rows[hold][0]) / 1e6
    wait = next(k for k in range(hold + 1, len(rows)) if rows[k + 1][0] - rows[k][0] > 1000)
    cut = rows[wait + 1][0] - rows[wait][0] - 40            # Python is slow after the first bit: that is left out
    rows = rows[:wait + 1] + [(t - cut, v) for t, v in rows[wait + 1:]]
    first = next(k for k in range(hold, 0, -1) if rows[k][0] < rows[hold][0] - 160)
    sent = [e for e in rises(rows, first, 2) if e[0] < rows[hold][0] + 1]
    got = rises(rows, hold, 0)
    byte = [int(''.join(str(b) for _, b in edges), 2) for edges in (sent, got)]
    assert len(sent) == len(got) == 8
    a, b = rows[hold][0] - 160, rows[hold][0] + 6
    c, d = got[0][0] - 25, got[7][0] + 30

    def x(t):
        if t <= b:
            return LEFT + (CUT - LEFT) * (max(t, a) - a) / (b - a)
        return GO + (RIGHT - GO) * min(max(t - c, 0) / (d - c), 1)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 400" font-family="Arial, sans-serif" fill="%s">' % INK,
           '<title>The thermometer sends %d. The clock stands still for %.1f s. MicroPython reads %d</title>' % (byte[0], held, byte[1]),
           '<rect width="960" height="400" fill="#ffffff"/>',
           '<text x="28" y="36" font-size="20" font-weight="bold">One byte on an I2C bus, on both sides of the chip</text>',
           '<text x="28" y="60" font-size="14" fill="%s">The four wires of the simulated board, as recorded. '
           'The dots mark where a bit is read</text>' % SOFT,
           '<rect x="%d" y="86" width="%d" height="250" fill="#f3f5f8"/>' % (CUT, GO - CUT)]
    for k, line in enumerate(('%.1f s' % held, 'the clock', 'stays low')):
        out.append('<text x="%d" y="%d" font-size="%d" text-anchor="middle"%s>%s</text>'
                   % ((CUT + GO) // 2, 216 + 20 * k, 13 if k else 18, '' if k else ' font-weight="bold"', line))
    for who, name, pin, base in ROWS:
        out.append('<text x="28" y="%d" font-size="15" font-weight="bold">%s</text>' % (base - 8, who))
        out.append('<text x="%d" y="%d" font-size="13" text-anchor="end" fill="%s">%s</text>' % (LEFT - 12, base - 8, SOFT, name))
        for low, high in ((a, b), (c, d)):
            level = [v >> pin & 1 for t, v in rows if t <= low][-1]
            path = 'M%.1f %d' % (x(low), base - 24 * level)
            for t, v in rows:
                if low < t < high and v >> pin & 1 != level:
                    level ^= 1
                    path += 'H%.1fV%d' % (x(t), base - 24 * level)
            out.append('<path d="%sH%.1f" fill="none" stroke="%s" stroke-width="2"/>' % (path, x(high), INK))
        out.append('<path d="M%d %dH%d" stroke="%s" stroke-width="2" stroke-dasharray="3 5"/>'
                   % (CUT, base - 24 * (rows[hold][1] >> pin & 1), GO, SOFT))
    for edges, base, color, text in ((sent, 180, BLUE, 'it sends'), (got, 320, RED, 'it reads')):
        for t, bit in edges:
            out.append('<circle cx="%.1f" cy="%d" r="4" fill="%s"/>' % (x(t), base - 24 * bit, color))
            out.append('<text x="%.1f" y="%d" font-size="13" text-anchor="middle" fill="%s">%d</text>' % (x(t), base + 20, color, bit))
    out.append('<text x="%d" y="100" font-size="15" font-weight="bold" fill="%s">The thermometer sends %d</text>' % (LEFT, BLUE, byte[0]))
    out.append('<text x="%d" y="236" font-size="15" font-weight="bold" fill="%s">After go(%d), MicroPython reads %d</text>' % (GO + 8, RED, byte[1], byte[1]))
    out.append('<text x="%d" y="372" font-size="13" fill="%s">%.0f microseconds</text>' % (LEFT, SOFT, b - a))
    out.append('<text x="%d" y="372" font-size="13" fill="%s">%.0f microseconds, without a wait of %.1f ms in the first bit</text>' % (GO, SOFT, d - c, cut / 1000))
    return '\n'.join(out + ['</svg>', ''])


if __name__ == '__main__':
    (Path(__file__).parent / 'breakpoint.svg').write_text(picture(*read(sys.argv[1])), encoding='utf-8', newline='\n')
