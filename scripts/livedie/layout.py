"""The routes of the frozen layout, from its DEF: for each net the pieces of wire in the order in which the
signal reaches them, outward from the cell that drives it.

A piece is (layer, x0, y0, x1, y1) in nm, with the driver's side first. A piece is cut where another one meets
it. What two layers have at the same place counts as connected, because the DEF puts a via there."""
import collections
import re

CELL = 'sg13cmos5l_'
SRAM_BOX = (3360, 3780, 3360 + 416640, 3780 + 336460)


def lef(path):
    """{cell: (width, height, {pin: (direction, x, y)})} in nm, x and y in the middle of the first rectangle."""
    cells, pin = {}, None
    for line in open(path):
        w = line.split()
        if not w:
            continue
        if w[0] == 'MACRO':
            cell = [0, 0, {}]
            cells[w[1]] = cell
        elif w[0] == 'SIZE' and cells:
            cell[0], cell[1] = round(float(w[1]) * 1000), round(float(w[3]) * 1000)
        elif w[0] == 'PIN' and cells:
            pin, way = w[1], ''
        elif w[0] == 'DIRECTION' and pin:
            way = w[1]
        elif w[0] == 'RECT' and pin and pin not in cell[2]:
            x0, y0, x1, y1 = (float(v) * 1000 for v in w[1:5])
            cell[2][pin] = (way, (x0 + x1) / 2, (y0 + y1) / 2)
        elif w[0] == 'END' and len(w) > 1 and w[1] == pin:
            pin = None
    return cells


def place(cell, pin, spot):
    """Where a pin of a placed cell is."""
    w, h, pins = cell
    _, x, y = pins[pin]
    ox, oy, orient = spot
    if orient in ('S', 'FN'):
        x = w - x
    if orient in ('S', 'FS'):
        y = h - y
    return ox + x, oy + y


def read(def_path, lef_path):
    cells = lef(lef_path)
    out = {'nets': {}, 'pads': {}, 'cells': {}}
    part, net, pad = None, None, None
    point = re.compile(r'\( (\S+) (\S+)(?: \d+)? \)')
    for line in open(def_path):
        w = line.split()
        if not w:
            continue
        if w[0] in ('COMPONENTS', 'PINS', 'NETS', 'SPECIALNETS'):
            part = w[0]
        elif w[0] == 'END':
            part = None
        elif w[0] == 'DIEAREA':
            out['die'] = int(w[6]), int(w[7])
        elif part == 'COMPONENTS' and w[0] == '-':
            k = next((k for k, v in enumerate(w) if v in ('PLACED', 'FIXED')), None)
            out['cells'][w[1].replace('\\', '')] = (w[2], int(w[k + 2]), int(w[k + 3]), w[k + 5])
        elif part == 'PINS':
            if w[0] == '-':
                pad = w[1]
            if 'PLACED' in w or 'FIXED' in w:
                k = w.index('PLACED' if 'PLACED' in w else 'FIXED')
                out['pads'].setdefault(pad, (int(w[k + 2]), int(w[k + 3])))
        elif part == 'NETS':
            if w[0] == '-':
                net = {'pins': re.findall(r'\( (\S+) (\S+) \)', line), 'wires': []}
                net['pins'] = [(a.replace('\\', ''), b) for a, b in net['pins']]
                out['nets'][w[1].replace('\\', '')] = net
            elif ('ROUTED' in w or w[0] == 'NEW') and 'RECT' not in w:
                layer = w[2] if w[0] == '+' else w[1]
                spots = point.findall(line)
                x, y = int(spots[0][0]), int(spots[0][1])
                if len(spots) == 1:
                    net['wires'].append((layer, x, y, x, y))
                for a, b in spots[1:]:
                    nx, ny = x if a == '*' else int(a), y if b == '*' else int(b)
                    net['wires'].append((layer, x, y, nx, ny))
                    x, y = nx, ny
            elif w[0] == '(':
                net['pins'] += [(a.replace('\\', ''), b) for a, b in re.findall(r'\( (\S+) (\S+) \)', line)]
    for net in out['nets'].values():
        driver(out, cells, net)
        net['wires'] = outward(net['wires'], net['at'])
        net['length'] = sum(abs(x1 - x0) + abs(y1 - y0) for _, x0, y0, x1, y1 in net['wires'])
    return out


def driver(chip, cells, net):
    """The pin that drives the net, and where it is."""
    for inst, pin in net['pins']:
        if inst == 'PIN':
            if pin.startswith(('ui_in', 'uio_in', 'clk', 'rst_n', 'ena')):
                net['driver'], net['at'] = ('pad', pin), chip['pads'][pin]
                return
        elif inst == 'sram':
            if pin.startswith('A_DOUT'):
                x0, y0, x1, y1 = SRAM_BOX
                near = min(((x, y) for w in net['wires'] for x, y in (w[1:3], w[3:5])),
                           key=lambda p: max(p[0] - x1, 0) + max(p[1] - y1, 0), default=(x1, y1))
                net['driver'], net['at'] = ('sram', pin), near
                return
        else:
            kind, *spot = chip['cells'][inst]
            if cells[kind][2][pin][0] == 'OUTPUT':
                net['driver'], net['at'] = (inst, pin), place(cells[kind], pin, spot)
                return
    net['driver'], net['at'] = ('none', ''), net['wires'][0][1:3] if net['wires'] else (0, 0)


def outward(wires, at):
    """Cuts the pieces where they meet, then orders them by a walk from `at`, the nearest point of the wire."""
    ends = {p for w in wires for p in (w[1:3], w[3:5])}
    if not ends:
        return []
    rows, columns = collections.defaultdict(list), collections.defaultdict(list)
    for x, y in ends:
        rows[y].append(x)
        columns[x].append(y)
    link = collections.defaultdict(dict)
    for layer, x0, y0, x1, y1 in wires:
        if y0 == y1:
            stops = [(x, y0) for x in sorted(x for x in rows[y0] if min(x0, x1) <= x <= max(x0, x1))]
        else:
            stops = [(x0, y) for y in sorted(y for y in columns[x0] if min(y0, y1) <= y <= max(y0, y1))]
        for a, b in zip(stops, stops[1:]):
            link[a].setdefault(b, layer)
            link[b].setdefault(a, layer)
    left, out = set(ends), []
    while left:                                           # a second round only if the wire is in parts
        here = min(left, key=lambda p: (abs(p[0] - at[0]) + abs(p[1] - at[1]), p))
        queue = collections.deque([here])
        left.discard(here)
        while queue:
            a = queue.popleft()
            for b, layer in sorted(link[a].items()):
                if b in left:
                    left.discard(b)
                    out.append((layer, *a, *b))
                    queue.append(b)
    return out


def is_clock(name):
    return 'clk' in name


if __name__ == '__main__':
    import pickle
    import sys
    chip = read(f'{sys.argv[1]}/layout.def', f'{sys.argv[1]}/cells.lef')
    nets = chip['nets']
    print(len(nets), 'nets', sum(len(n['wires']) for n in nets.values()), 'pieces',
          sum(n['length'] for n in nets.values()) / 1e9, 'm;', 'no driver:', sum(n['driver'][0] == 'none' for n in nets.values()))
    pickle.dump(chip, open(f'{sys.argv[1]}/chip.pickle', 'wb'))
