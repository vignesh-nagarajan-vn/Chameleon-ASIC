"""One USB transaction from the chip's pins, as an SVG figure.

Input: the JSON that sim/test_usb_device_chip.py writes when H1_WIRE is
set (every change of D+ and D- on the shared pair, and the host's packet
log). Output: D+ and D- over time for one IN transaction (the host's IN
token, the chip's DATA reply, the host's ACK), each packet named, with who
drove the pair and the chip's measured turnaround.

    H1_WIRE=wire.json make -C demos/usb/sim COCOTB_TEST_MODULES=test_usb_device_chip \\
        COCOTB_TEST_FILTER=chip_enumerates
    python3 demos/usb/figures/wire_svg.py wire.json demos/usb/figures/in-transaction.svg

Static image, light background; colors are slots 1 and 2 of a validated
categorical palette, and every trace is labelled, so color is never the
only cue.
"""

import json
import sys

DP, DM = '#257de0', '#f47230'          # categorical slots 1 and 2
TEXT, TEXT2, GRID = '#191919', '#666666', '#e6e6e6'
BAND = {'host': '#f2f2f2', 'chip': '#e8f0fb'}
W, LEFT, RIGHT = 960, 70, 20


def pick(trace, which):
    """Start and end (ns) of the which-th IN token answered by DATA, with
    the reply and the ACK after it."""
    found = 0
    for k in range(len(trace) - 2):
        (t0, w0, p0), (t1, w1, p1), (t2, w2, p2) = trace[k:k + 3]
        if (w0 == 'host' and p0.startswith('IN ') and w1 == 'device'
                and p1.startswith('DATA') and w2 == 'host' and p2 == 'ACK'):
            if which == 'key' and p0.endswith('ep 1') and p1.split('[')[1][6:8] != '00':
                return k          # the first key press from endpoint 1
            if found == which:
                return k
            found += 1
    raise SystemExit('no IN transaction number %d in the trace' % which)


def main(src, out, which='key'):
    d = json.load(open(src))
    ns_per_clock = 1e9 / d['clock_hz']
    bit_ns = d['bit_clocks'] * ns_per_clock
    trace = d['trace']
    k = pick(trace, which)
    t_in = trace[k][0]
    # the packet log stamps a host packet when it starts and a device packet
    # when its EOP is seen; the window runs from the token to after the ACK
    t0 = t_in - 4 * bit_ns
    t1 = trace[k + 2][0] + 26 * bit_ns     # an ACK is 19 bits with its EOP
    edges = [(c * ns_per_clock, dp, dm) for c, dp, dm in d['edges']]

    def level_at(t):
        v = edges[0]
        for e in edges:
            if e[0] > t:
                break
            v = e
        return v[1], v[2]

    inside = [e for e in edges if t0 <= e[0] <= t1]
    pts = [(t0,) + level_at(t0)] + inside + [(t1,) + level_at(t1)]

    def x(t):
        return LEFT + (t - t0) / (t1 - t0) * (W - LEFT - RIGHT)

    rows = {'D+': (DP, 1, 120), 'D-': (DM, 2, 200)}   # colour, index, baseline y
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="300" '
           'viewBox="0 0 %d 300" font-family="Helvetica, Arial, sans-serif">' % (W, W),
           '<rect width="100%" height="100%" fill="#ffffff"/>']

    # Packets from the wire itself: a packet starts when the pair leaves J
    # and ends at the SE0-to-J edge of its EOP. They pair up in order with
    # the host's log: token, reply, handshake.
    bursts, start, prev = [], None, (0, 1)
    for t, dp, dm in inside:
        if start is None and (dp, dm) != (0, 1):
            start = t
        elif start is not None and prev == (0, 0) and (dp, dm) == (0, 1):
            bursts.append((start, t))
            start = None
        prev = (dp, dm)
    if len(bursts) < 3:
        raise SystemExit('expected 3 packets in the window, found %d' % len(bursts))
    t1 = bursts[2][1] + 1.5 * bit_ns     # end the window just after the ACK
    inside = [e for e in edges if t0 <= e[0] <= t1]
    pts = [(t0,) + level_at(t0)] + inside + [(t1,) + level_at(t1)]
    spans = []
    for (s_, e_), j in zip(bursts[:3], range(k, k + 3)):
        who = 'chip' if trace[j][1] == 'device' else 'host'
        spans.append((s_, e_ + bit_ns, who, trace[j][2]))
    for s, e, who, what in spans:
        svg.append('<rect x="%.1f" y="70" width="%.1f" height="160" fill="%s"/>'
                   % (x(s), x(e) - x(s), BAND[who]))
        label = 'host: ' + what if who == 'host' else 'chip: ' + what + ', the report for key h'
        svg.append('<text x="%.1f" y="62" font-size="13" fill="%s">%s</text>'
                   % (x(s), TEXT, label))

    # time axis in microseconds, recessive grid
    step_us = 10
    t = 0.0
    while t0 + t * 1000 <= t1:
        xx = x(t0 + t * 1000)
        svg.append('<line x1="%.1f" y1="70" x2="%.1f" y2="236" stroke="%s"/>' % (xx, xx, GRID))
        svg.append('<text x="%.1f" y="252" font-size="11" fill="%s" text-anchor="middle">'
                   '%d</text>' % (xx, TEXT2, t))
        t += step_us
    svg.append('<text x="%d" y="272" font-size="11" fill="%s" text-anchor="middle">'
               'microseconds (one bit is %.2f us at 1.5 Mbit/s)</text>'
               % ((W + LEFT) // 2, TEXT2, bit_ns / 1000))

    for name, (colour, idx, base) in rows.items():
        path = []
        prev = None
        for p in pts:
            y = base - 34 * p[idx]
            if prev is not None:
                path.append('L%.1f,%.1f' % (x(p[0]), prev))
            path.append(('M' if not path else 'L') + '%.1f,%.1f' % (x(p[0]), y))
            prev = y
        svg.append('<path d="%s" fill="none" stroke="%s" stroke-width="2" '
                   'stroke-linejoin="round"/>' % (' '.join(path), colour))
        svg.append('<text x="%d" y="%d" font-size="14" font-weight="bold" fill="%s" '
                   'text-anchor="end">%s</text>' % (LEFT - 12, base - 12, TEXT, name))

    # the chip's turnaround: end of the host's token to the chip's first drive
    # USB 2.0 7.1.18.1 measures from the SE0-to-J edge of the host's EOP
    ta = (bursts[1][0] - bursts[0][1]) / bit_ns
    svg.append('<text x="%d" y="24" font-size="15" font-weight="bold" fill="%s">'
               'The chip sends a key press: one IN transaction on its D+/D- pair (RTL simulation)</text>'
               % (LEFT, TEXT))
    svg.append('<text x="%d" y="42" font-size="12" fill="%s">Shaded: who drives the pair. '
               'The chip starts its reply about %.1f bit times after the host\'s packet '
               '(USB allows 6.5).</text>' % (LEFT, TEXT2, ta))
    svg.append('</svg>')
    open(out, 'w').write('\n'.join(svg) + '\n')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], *(a if a == 'key' else int(a) for a in sys.argv[3:]))
