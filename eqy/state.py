"""Turn the synchronous designs into combinational next-state problems.

Names and the synthesis source map suggest pairings only. EQY must prove
the output, clock, reset and D equations for every possible state.
"""
import json
import sys
from collections import defaultdict
from itertools import count
from pathlib import Path


def top(path):
    return next(m for name, m in json.loads(Path(path).read_text())['modules'].items()
                if name.startswith("tt_um"))


def source(cell):
    return cell["attributes"]["src"].split("/")[-1]


def read(side):
    mod = top(side + ".json")
    regs = {cell['connections']['Q'][0]: cell
            for cell in mod['cells'].values() if 'DFF' in cell["type"]}
    names = {}
    for name, wire in mod['netnames'].items():
        if wire["hide_name"]:
            continue
        for i, bit in enumerate(wire["bits"], wire.get("offset", 0)):
            if bit in regs:
                key = f"{name}[{i}]" if len(wire["bits"]) > 1 else name
                names[key] = bit
    return regs, names, mod


gr, gn, gm = read('gold')
tr, tn, tm = read('gate')
pairs = {gn[name]: tn[name] for name in sorted(gn.keys() & tn.keys())}
print(len(pairs), "directly named Q bits")
# Yosys numbers cell instances in sorted identifier order when writing
# Verilog. Recover source locations from the same harden's synthesis JSON.
# This resolves, in particular, flops implemented in negative logic.
synthesis = top(sys.argv[1])
order = [source(c) for _, c in sorted(synthesis['cells'].items()) if 'dfrbpq' in c['type']]
gate = [tn[n] for n in sorted(tn) if n.endswith(".IQ")]
assert len(order) == len(gate) == len(tr)
remaining = set(tr) - set(pairs.values())
groups = defaultdict(list)
for q, line in zip(gate, order):
    if q in remaining:
        groups[line].append(q)
for name, c in sorted(gm["cells"].items(), key=lambda t: int(t[0].split("$")[-1])
                      if "DFF" in t[1]["type"] else 0):
    if "DFF" in c["type"]:
        q = c["connections"]["Q"][0]
        if q not in pairs and groups[source(c)]:
            pairs[q] = groups[source(c)].pop(0)
assert len(pairs) == len(set(pairs.values())) == len(tr), "Ambiguous or missing state matches"
extra = sorted(set(gr) - pairs.keys())
print(len(pairs), "matched state bits,", len(extra), "independent RTL-only inputs")
with open("state.tsv", "w") as report:
    for i, q in enumerate(list(pairs) + extra):
        print(i, source(gr[q]), q, pairs.get(q, "-"), sep="\t", file=report)


def cut(side, mod, regs, bits):
    cells = mod["cells"]
    wires = mod["netnames"]
    ports = mod["ports"]
    ids = count(max(b for w in wires.values() for b in w["bits"] if isinstance(b, int)) + 1)
    for name, c in list(cells.items()):
        if "DFF" in c["type"] or c["type"] == "$scopeinfo":
            del cells[name]
    wires.clear()

    def invert(a, y):
        cells[f"$invert{y}"] = dict(type="$_NOT_", hide_name=1,
                                     port_directions={"A":"input","Y":"output"},
                                     connections={"A":[a],"Y":[y]})

    qin, data, clocks, reset = [], [], [], []
    for q in bits:
        c = regs[q]
        p = c["connections"]
        t = c["type"]
        assert t in ("$_DFF_P_", "$_DFF_PN0_", "$_DFF_PN1_", "$_DFF_PP0_"), t
        clocks.extend(p["C"])
        r = p.get("R", ["0"])[0]
        if "PN" in t:
            new = next(ids)
            invert(r, new)
            r = new
        reset.append(r)
        d = p["D"][0]
        if t == "$_DFF_PN1_":
            iq, od = next(ids), next(ids)
            invert(iq, q)
            invert(d, od)
            q, d = iq, od
        qin.append(q)
        data.append(d)

    ports["current"] = dict(direction="input", bits=qin)
    if extra:
        ports["independent"] = dict(direction="input", bits=extra if side=="gold"
                                    else [next(ids) for _ in extra])
    for key, signal in (("clock", clocks), ("reset", reset), ("next", data)):
        for i in range(0, len(signal), 128):
            ports[f"{key}_{i:04d}"] = dict(direction="output", bits=signal[i:i+128])
    for name, port in ports.items():
        wires[name] = dict(hide_name=0, bits=port["bits"])
    Path(side + "_cut.json").write_text(json.dumps({"modules": {"chip": mod}}))


cut("gold", gm, gr, pairs.keys())
cut("gate", tm, tr, pairs.values())
