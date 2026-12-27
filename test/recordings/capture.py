"""Reads the recordings of the sigrok project (sigrok-dumps): signals that
people took from real devices with a logic analyzer.

    r = Recording('dsi/rako_wda-600/rako_wda-600_dsi.sr')
    r.line('D0')           # Line: the first level, and the times of all edges in us

The files are public domain. They are not in this repository: fetch() gets the
commit below once. DUMPS names another copy."""

import os
import random
import re
import subprocess
import zipfile

URL = 'https://github.com/sigrokproject/sigrok-dumps.git'
COMMIT = '0ad13477abc959d37fc9a5acbd23901c371c9c76'
DUMPS = os.environ.get('DUMPS') or os.path.join(
    os.path.expanduser('~'), '.cache', 'chameleon', 'sigrok-dumps')
UNITS = {'Hz': 1, 'kHz': 1e3, 'MHz': 1e6, 'GHz': 1e9}


def fetch():
    if not os.path.isdir(DUMPS):
        subprocess.run(['git', 'init', '-q', DUMPS], check=True)
        subprocess.run(['git', '-C', DUMPS, 'fetch', '-q', '--depth', '1', URL, COMMIT], check=True)
        subprocess.run(['git', '-C', DUMPS, 'checkout', '-q', 'FETCH_HEAD'], check=True)
    return DUMPS


class Line:
    """One wire: its first level and the times in us at which it changes."""

    def __init__(self, first, edges, length):
        self.first, self.edges, self.length = first, edges, length

    def inverted(self):
        return Line(1 - self.first, self.edges, self.length)


def bent(line):
    """The line with every edge as recorded, or changed as the variable BEND
    says (test/recordings/bent.py): `rate:0.97` plays 3 % faster. The other
    changes are in parts of the shortest pulse: `rise:0.1` delays every rising
    edge, `fall:0.1` every falling one, `noise:0.1` moves each edge by up to
    that much, and `first:0.2` delays the first edge after a pause."""
    how, e = os.environ.get('BEND', ''), line.edges
    if not how or len(e) < 4:
        return line
    kind, part = how.split(':')[0], float(how.split(':')[1])
    if kind == 'rate':
        return Line(line.first, [t * part for t in e], line.length * part)
    widths = sorted(b - a for a, b in zip(e, e[1:]))
    pulse = widths[len(widths) // 200]
    rng, out = random.Random(1), []
    for k, t in enumerate(e):
        rises = line.first ^ k & 1 == 0
        if kind == 'noise':
            t += rng.uniform(-part, part) * pulse
        elif (kind == 'rise' and rises or kind == 'fall' and not rises
              or kind == 'first' and (k == 0 or t - e[k - 1] > 20 * pulse)):
            t += part * pulse
        out.append(max(t, out[-1] + .001) if out else t)
    return Line(line.first, out, line.length)


class Recording:
    def __init__(self, name):
        self.name = name
        with zipfile.ZipFile(os.path.join(fetch(), name)) as z:
            meta = z.read('metadata').decode()

            def field(key):
                found = re.search(r'^%s ?= ?(.*)$' % key, meta, re.M)
                return found and found[1].strip()
            rate = field('samplerate')
            self.rate = float(rate.split()[0]) * UNITS[rate.split()[1]] if rate else None
            self.size = int(field('unitsize') or 1)
            self.names = {n.strip(): int(k) - 1 for k, n in
                          re.findall(r'^probe(\d+) ?= ?(.*)$', meta, re.M)}
            parts = [n for n in z.namelist() if n.startswith('logic-1')]
            parts.sort(key=lambda n: int(n.split('-')[2]) if n.count('-') == 2 else 0)
            self.data = b''.join(z.read(n) for n in parts)
        self.length = len(self.data) // self.size

    def line(self, name):
        """The wire with this name in the file, or with this bit number."""
        bit = name if isinstance(name, int) else self.names[name]
        plane = self.data[bit // 8::self.size].translate(
            bytes(v >> bit % 8 & 1 for v in range(256)))
        first, at, edges, us = plane[0], 0, [], 1e6 / self.rate
        level = first
        while (at := plane.find(1 - level, at)) >= 0:
            edges.append(at * us)
            level = 1 - level
        return bent(Line(first, edges, self.length * us))


def cut(lines, begin, end):
    """The same time window of several lines."""
    out = []
    for x in lines:
        before = sum(t <= begin for t in x.edges)
        out.append(Line(x.first ^ before & 1,
                        [t - begin for t in x.edges[before:] if t < end], min(end, x.length) - begin))
    return out


def shorten(lines, quiet):
    """Cuts every pause in which no line moves down to `quiet` us. The bits
    keep their times. Returns the lines and the time that was left out."""
    edges = sorted((t, n) for n, x in enumerate(lines) for t in x.edges)
    result, gone, last = [[] for _ in lines], 0, 0
    for t, n in edges:
        gone += max(0, t - last - quiet)
        last = t
        result[n].append(t - gone)
    end = last - gone + min(quiet, max(x.length for x in lines) - last)
    return [Line(x.first, r, end) for x, r in zip(lines, result)], gone


def samples(lines, rate, tail=0):
    """One sample each 1/rate s, bit k is lines[k]. For sigrok."""
    step, end = 1e6 / rate, max(x.length for x in lines) + tail
    word = sum(x.first << n for n, x in enumerate(lines))
    result = []
    for t, n in sorted((t, n) for n, x in enumerate(lines) for t in x.edges):
        result += [word] * (round(t / step) - len(result))
        word ^= 1 << n
    return result + [word] * (round(end / step) - len(result))
