"""Static IR drop of the routed layout, from its own power grid.

    python scripts/ir_drop.py FINAL_DIR POWER_RPT PDK_DIR RUN     # writes docs/ir-drop.md

Needs scipy. FINAL_DIR is `final/` of a harden, POWER_RPT the nom_typ power.rpt
of its *-openroad-stapostpnr step, PDK_DIR the folder ihp-sg13cmos5l, RUN the
number of the CI gds run.

LibreLane's report is off: OpenROAD stops at the SRAM's layout view
(src/config.json). This script solves the same problem with less detail. It
reads the stripes, rails and vias of VPWR and VGND from the final DEF and the
sheet and via resistances from the PDK's technology LEF, and solves the
resistor network of each net (scipy).

Currents: the power of each group in the STA power report at 1.2 V. The SRAM's
is spread along the stripes over the macro. The rest is spread over the
standard cells by area, each at its place in the row. There is no vector:
report_power assumes activity, so the page also gives the power at which the
drop would reach 5% of the supply. The network is linear, so that is exact.

Supply: how the shuttle feeds the stripes is not in our data. Two cases bound
it from the bad side: ideal sources at both ends of each stripe, and at the
bottom end only. Any strap in between lowers the drop.
"""
import csv
import os
import re
import sys

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOP = 'tt_um_vignesh_nagarajan_vn_chameleon'
MACRO = 'RM_IHPSG13_1P_1024x32_c2_bm_bist'
VDD = 1.2
PASSIVE = 'fill|decap|antenna|tap'   # cells that draw no current of their own
STEP = 5000                      # split long stripes every 5 um (DEF units)


def tech(pdk):
    """{layer: ohms per square or per cut}"""
    text = open(os.path.join(pdk, 'libs.ref/sg13cmos5l_stdcell/lef/sg13cmos5l_tech.lef')).read()
    out = {}
    for m in re.finditer(r'^LAYER (\w+)\n(.*?)^END \1', text, re.M | re.S):
        r = re.search(r'^\s*RESISTANCE (?:RPERSQ )?([\d.]+)', m[2], re.M)
        if r:
            out[m[1]] = float(r[1])
    return out


def cell_sizes(pdk):
    out = {}
    for lib in ('sg13cmos5l_stdcell', 'sg13cmos5l_sram'):
        folder = os.path.join(pdk, 'libs.ref', lib, 'lef')
        for f in sorted(os.listdir(folder)):
            text = open(os.path.join(folder, f), errors='replace').read()
            for m in re.finditer(r'^MACRO (\S+)\n(.*?)^END \1', text, re.M | re.S):
                s = re.search(r'SIZE\s+([\d.]+)\s+BY\s+([\d.]+)', m[2])
                if s:
                    out[m[1]] = float(s[1]) * 1000, float(s[2]) * 1000
    return out


def read_def(path):
    text = open(path).read()
    assert 'UNITS DISTANCE MICRONS 1000' in text
    cells = [(m[1], int(m[2]), int(m[3])) for m in re.finditer(
        r'^\s*- \S+ (\S+) .*?\+ (?:PLACED|FIXED) \( (-?\d+) (-?\d+) \)', text, re.M)]
    special = text[text.index('\nSPECIALNETS'):text.index('\nEND SPECIALNETS')]
    nets = {}
    for part in re.split(r'\n\s*- (?=VPWR|VGND)', special)[1:]:
        wires, vias = [], []
        for m in re.finditer(r'(?:ROUTED|NEW) (\w+) (\d+) \+ SHAPE \w+ \( (\d+) (\d+) \)'
                             r'(?: \( (\S+) (\S+) \)| (\w+))', part):
            layer, w, x, y = m[1], int(m[2]), int(m[3]), int(m[4])
            if m[7]:
                vias.append((m[7], x, y))
            else:
                x2 = x if m[5] == '*' else int(m[5])
                y2 = y if m[6] == '*' else int(m[6])
                wires.append((layer, w, min(x, x2), min(y, y2), max(x, x2), max(y, y2)))
        nets[part.split()[0]] = wires, vias
    return cells, nets


def solve(net, cells, sizes, ohms, i_cells, i_macro, ends):
    """Worst and mean drop at the cells, worst at the macro, in volts."""
    wires, vias = net
    stripes = [w for w in wires if w[0] == 'Metal4']
    rails = [w for w in wires if w[0] == 'Metal1']
    assert len(stripes) + len(rails) == len(wires)
    # One stack of three via arrays, 1 by 5 cuts each, joins a rail to a stripe.
    stacks = {}
    for name, x, y in vias:
        n = re.fullmatch(r'via(\d)_\d_\d+_\d+_(\d+)_(\d+)_\d+_\d+', name)
        stacks.setdefault((x, y), {})[n[1]] = int(n[2]) * int(n[3])
    nodes, edges, fixed = {}, [], set()

    def node(*key):
        return nodes.setdefault(key, len(nodes))

    def chain(keys, at, width, rs):
        for a, b in zip(keys, keys[1:]):
            edges.append((node(*a), node(*b), rs * (at(b) - at(a)) / width))

    boxes = [(x, y, *sizes[c]) for c, x, y in cells if c == MACRO]
    load = {}
    over = []
    for s, (_, w, x, y1, _, y2) in enumerate(stripes):
        ys = {y1, y2, *range(y1, y2, STEP)}
        ys |= {y for (vx, y) in stacks if abs(vx - x) <= w / 2 and y1 <= y <= y2}
        ys = sorted(ys)
        chain([('s', s, y) for y in ys], lambda k: k[2], w, ohms['Metal4'])
        fixed.add(node('s', s, y1))
        if ends == 2:
            fixed.add(node('s', s, y2))
        over += [node('s', s, y) for y in ys for bx, by, bw, bh in boxes
                 if bx <= x <= bx + bw and by <= y <= by + bh]
    for n in over:
        load[n] = load.get(n, 0) + i_macro / len(over)
    # Rails: a node at each via stack and at the middle of each cell.
    row = {}
    for r, (_, w, x1, y, x2, _) in enumerate(rails):
        row.setdefault(y, []).append((x1, x2, r, w))
    points = {r: set() for r in range(len(rails))}
    for (x, y), v in stacks.items():
        assert set(v) == {'1', '2', '3'}, 'a stack with a hole'
        s = [k for k, t in enumerate(stripes) if abs(t[2] - x) <= t[1] / 2 and t[3] <= y <= t[5]]
        r = [r for x1, x2, r, _ in row.get(y, []) if x1 <= x <= x2]
        assert len(r) == 1 and s, (x, y)
        points[r[0]].add(x)
        edges.append((node('s', s[0], y), node('r', r[0], x),
                      sum(ohms['Via' + k] / n for k, n in v.items())))
    std = [(x, y, *sizes[c]) for c, x, y in cells
           if c != MACRO and not re.search(PASSIVE, c, re.I)]
    area = sum(w * h for _, _, w, h in std)
    at_cell = []
    for x, y, w, h in std:
        mid = x + w / 2
        hit = [r for e in (y, y + h) for x1, x2, r, _ in row.get(e, []) if x1 <= mid <= x2]
        assert len(hit) == 1, (x, y, hit)
        points[hit[0]].add(mid)
        n = node('r', hit[0], mid)
        load[n] = load.get(n, 0) + i_cells * w * h / area
        at_cell.append(n)
    for r, (_, w, *_rest) in enumerate(rails):
        chain([('r', r, x) for x in sorted(points[r])], lambda k: k[2], w, ohms['Metal1'])

    n = len(nodes)
    a, b, res = (np.array(v) for v in zip(*edges))
    g = 1 / res
    lap = csr_matrix(coo_matrix((np.concatenate([g, g, -g, -g]),
                                 (np.concatenate([a, b, a, b]), np.concatenate([a, b, b, a]))),
                                (n, n)))
    _, part = connected_components(lap, directed=False)
    fed = {part[f] for f in fixed}
    assert all(part[k] in fed for k in load), 'a load with no path to the supply'
    free = np.array([k for k in range(n) if k not in fixed and part[k] in fed])
    i = np.zeros(n)
    for k, amps in load.items():
        i[k] = amps
    v = np.zeros(n)
    v[free] = spsolve(lap[free][:, free].tocsc(), i[free])
    total = sum(g[k] * (v[b[k]] + v[a[k]]) for k in range(len(g)) if (a[k] in fixed) != (b[k] in fixed))
    assert abs(total - i_cells - i_macro) < 1e-6 * total + sum(i[list(fixed)]), 'current is lost'
    cell = v[at_cell]
    return dict(worst=cell.max(), mean=cell.mean(), macro=v[over].max(), nodes=n,
                stripes=len(stripes), rails=len(rails), stacks=len(stacks), cells=len(std))


def main():
    final, report, pdk, run = sys.argv[1:]
    metrics = dict(csv.reader(open(os.path.join(final, 'metrics.csv'))))
    slack = min(float(x) for k, x in metrics.items() if k.startswith('timing__setup__ws__corner:'))
    text = open(report).read()
    power = {m[1]: float(m[2]) for m in re.finditer(
        r'^(\w+)\s+(?:\S+\s+){3}(\S+)\s+[\d.]+%', text, re.M)}
    macro, total = power['Macro'], power['Total']
    cells, nets = read_def(os.path.join(final, 'def', TOP + '.def'))
    diodes = sum(bool(re.search('antenna', c, re.I)) for c, _, _ in cells)
    sizes, ohms = cell_sizes(pdk), tech(pdk)
    out = {(net, ends): solve(nets[net], cells, sizes, ohms, (total - macro) / VDD,
                              macro / VDD, ends)
           for net in ('VPWR', 'VGND') for ends in (2, 1)}
    v = out['VPWR', 2]
    rows, both = [], {}
    for ends, name in ((2, 'Both ends of each stripe'), (1, 'Bottom end only')):
        p, g = out['VPWR', ends], out['VGND', ends]
        both[ends] = p['worst'] + g['worst']
        rows.append(f"| {name} | {1e3 * p['worst']:.1f} mV | {1e3 * g['worst']:.1f} mV | "
                    f"{1e3 * both[ends]:.1f} mV ({100 * both[ends] / VDD:.2f}%) | "
                    f"{1e3 * max(p['macro'], g['macro']):.1f} mV | "
                    f"{1e3 * total * 0.05 * VDD / both[ends]:.0f} mW |")
    page = f"""# Static IR Drop

Generated by `scripts/ir_drop.py`. LibreLane's own report is off, because
OpenROAD stops at the SRAM's layout view (`src/config.json`). The script solves
the resistor network of each supply net: {v['stripes']} Metal4 stripes, {v['rails']} Metal1 rails
and {v['stacks']:,} via stacks for VPWR, as they are in the final DEF, with the sheet and
via resistances of the PDK's technology LEF.

From CI [gds run {run}](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/{run}).

Load: {1e3 * total:.1f} mW at {VDD} V, {1e3 * macro:.1f} mW of it in the SRAM, from the typical-corner
power report of static timing. {v['cells']:,} cells share the rest by area. The
layout has {v['cells'] + diodes:,} standard cells. The other {diodes} are antenna diodes, which
draw no current.

| Stripes fed at | Worst drop, VPWR | Worst rise, VGND | Sum | At the SRAM, one net | Power for a 5% sum |
|---|---:|---:|---:|---:|---:|
""" + '\n'.join(rows) + f"""

The sum adds the worst cell of each net, which need not be the same cell. The
slow timing corner, which the layout meets with {slack:+.3f} ns, assumes 1.08 V at every
cell: 120 mV below nominal.

**What this does not show.** How the shuttle's top level feeds the stripes is
not in our data; both cases above are worse than a grid with straps in
between. The power report assumes switching activity, with no real program, so
the last column says how much power it would take to use up 5% of the supply.
Sharing by area spreads the flip-flops' current more evenly than it is. The drop inside the SRAM, the pads and the package are not included. It is a
static average: there is no dynamic drop and no decoupling.
"""
    with open(os.path.join(ROOT, 'docs', 'ir-drop.md'), 'w', newline='\n') as f:
        f.write(page)
    print(page)


if __name__ == '__main__':
    main()
