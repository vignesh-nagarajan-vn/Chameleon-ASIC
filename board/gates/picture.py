#!/usr/bin/env python3
"""results.json as a picture: python3 board/gates/picture.py  (--check: is it up to date?)"""
import json
import sys
from itertools import accumulate
from pathlib import Path

HERE = Path(__file__).parent
INK, SOFT, GRID, BLUE = '#172d46', '#5b6b7c', '#dfe5ec', '#2f6db5'
LEFT, RIGHT, TOP, BOTTOM = 64, 700, 92, 372


def picture(results):
    deep, first = results['deeptest'], results['selftest']
    share = [0] + [100 * n / deep['faults'] for n in accumulate(deep['noticed'])]
    self_share = 100 * first['noticed'] / first['faults']

    def x(k):
        return LEFT + (RIGHT - LEFT) * k / (len(share) - 1)

    def y(p):
        return BOTTOM - (BOTTOM - TOP) * p / 100
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 430" font-family="Arial, sans-serif" fill="%s">' % INK,
           '<title>Stuck gates that a first-day test notices: %.0f %% after %d blocks, against %.0f %% for the self-test</title>'
           % (share[-1], len(share) - 1, self_share),
           '<rect width="960" height="430" fill="#ffffff"/>',
           '<text x="28" y="36" font-size="20" font-weight="bold">Which broken gates does a first-day test notice?</text>',
           '<text x="28" y="60" font-size="14" fill="%s">One gate of the routed chip stuck at 0 or 1, in simulation. '
           'Share of the faults that a test notices</text>' % SOFT]
    for p in (0, 25, 50, 75, 100):
        out.append('<path d="M%d %.1fH%d" stroke="%s"/>' % (LEFT, y(p), RIGHT, GRID))
        out.append('<text x="%d" y="%.1f" font-size="13" text-anchor="end" fill="%s">%d %%</text>' % (LEFT - 8, y(p) + 4, SOFT, p))
    for k in [k for k in range(0, len(share), 20) if len(share) - 1 - k > 8] + [len(share) - 1]:
        out.append('<text x="%.1f" y="%d" font-size="13" text-anchor="middle" fill="%s">%d</text>' % (x(k), BOTTOM + 22, SOFT, k))
    out.append('<text x="%d" y="%d" font-size="13" fill="%s">Blocks of random programs</text>' % (LEFT, BOTTOM + 44, SOFT))
    out.append('<path d="M%d %.1fH%d" stroke="%s" stroke-width="2" stroke-dasharray="6 5"/>' % (LEFT, y(self_share), RIGHT, SOFT))
    out.append('<path d="M%s" fill="none" stroke="%s" stroke-width="2.5" stroke-linejoin="round"/>'
               % ('L'.join('%.1f %.1f' % (x(k), y(p)) for k, p in enumerate(share)), BLUE))
    out.append('<circle cx="%d" cy="%.1f" r="5" fill="%s"/>' % (RIGHT, y(share[-1]), BLUE))
    for p, head, line in ((share[-1], '%.0f %%: random programs' % share[-1], '{:,} faults tried'.format(deep['faults'])),
                          (self_share, '%.0f %%: the self-test' % self_share, '{:,} faults tried'.format(first['faults']))):
        out.append('<text x="%d" y="%.1f" font-size="15" font-weight="bold">%s</text>' % (RIGHT + 16, y(p) + 1, head))
        out.append('<text x="%d" y="%.1f" font-size="13" fill="%s">%s</text>' % (RIGHT + 16, y(p) + 19, SOFT, line))
    return '\n'.join(out + ['</svg>', ''])


if __name__ == '__main__':
    new = picture(json.loads((HERE / 'results.json').read_text(encoding='utf-8')))
    if sys.argv[1:] == ['--check']:
        sys.exit((HERE / 'coverage.svg').read_text(encoding='utf-8') != new and 'coverage.svg is stale')
    (HERE / 'coverage.svg').write_text(new, encoding='utf-8', newline='\n')
