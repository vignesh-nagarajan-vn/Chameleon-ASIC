"""Translate OpenSTA SDF for Icarus in an isolated copy of test/."""
import json
import re
import sys
from pathlib import Path

netlist, sdf, models, dest = map(Path, sys.argv[1:])
data = sdf.read_text()
assert "(TIMESCALE 1ns)" in data
wires = {}
drivers = {}
memory = {}
spec = {}
paths = 0
arc = re.compile(r"\((IOPATH|INTERCONNECT) (\S+) (\S+) \(([^)]*)\)(?: \(([^)]*)\))?\)")
instances = {}
for block in data.split(" (CELL\n")[1:]:
    kind = re.search(r'\(CELLTYPE "([^"]+)"', block)[1]
    name = re.search(r"\(INSTANCE\s*([^)]*)\)", block)[1]
    delays = {}
    for op, a, b, rise, fall in arc.findall(block):
        # Use max, merging conditional variants of a path by edge.
        pair = tuple(float(x.split(":")[-1] or 0) for x in (rise, fall or rise))
        if op == "INTERCONNECT":
            assert b not in wires
            wires[b] = pair
            drivers[b] = a
        elif kind.startswith("RM_"):
            assert a == "A_CLK" and b.startswith("A_DOUT[")
            memory[f"{name}.{b}"] = pair
        else:
            prev = delays.get((a, b), (0, 0))
            delays[a, b] = tuple(map(max, pair, prev))
    if delays:
        assert spec.setdefault(kind, set(delays)) == set(delays)
        paths += len(delays)
        # Bind SDF delays at elaboration. VVP otherwise searches a flat
        # list of thousands of scopes on every $sdf_annotate lookup.
        instances[name] = (kind, delays)
assert len(arc.findall(data)) == data.count("(IOPATH ") + data.count("(INTERCONNECT ")
assert len(wires) and len(memory) == 32 and paths
print(f"Annotating {paths} cell paths, {len(wires)} interconnects, {len(memory)} SRAM outputs")
print(f"Icarus cannot check the {data.count('(TIMINGCHECK')} TIMINGCHECK blocks.")
metrics_file = sdf.parents[2] / "metrics.json"
if metrics_file.is_file():
    metrics = json.loads(metrics_file.read_text())
    corner = sdf.parent.name
    for check in ("setup", "hold"):
        count = metrics.get(f"timing__{check}_vio__count__corner:{corner}", "unavailable")
        print(f"Separate static timing report, {corner} {check} violations: {count}")

# Compare the complete rise/fall delay histograms with the elaborated VVP.
Path("delays.json").write_text(json.dumps({
    "cells": [d for _, arcs in instances.values() for d in arcs.values()],
    "links": list(wires.values()) + list(memory.values()),
}))


def model(match):
    # Icarus does not drive delayed timing-check inputs. Wire them to the
    # pins. Keep the IHP logic and replace specify with the SDF path list.
    kind, body = match.groups()
    body = re.sub(r"\bspecify\b.*?\bendspecify\b", "", body, flags=re.S)
    if kind in spec:
        for pin in sorted(set(re.findall(r"delayed_(\w+)", body))):
            body += f"assign delayed_{pin} = {pin};\n"
        for a, b in sorted(spec[kind]):
            body += f"parameter real r_{a}_{b}=0, f_{a}_{b}=0;\n"
        body += "specify\n"
        for a, b in sorted(spec[kind]):
            body += f" ({a} => {b}) = (r_{a}_{b}, f_{a}_{b});\n"
        body += "endspecify\n"
    return f"module {kind}{body}endmodule"


dest.write_text(re.sub(r"(?m)^module (\w+)(.*?)endmodule", model, models.read_text().replace(
    "1ns/10ps", "1ns/1ps"), flags=re.S))

# Icarus cannot annotate the routed bus endpoints or the behavioral
# SRAM's indexed DOUT arcs. Insert delayed nets at each endpoint.
insert = []


def instance(match):
    kind, name, ports = match.groups()

    def port(m):
        pin, value = m.groups()
        bits = value.strip("{}").split(",")
        for i, bit in enumerate(bits):
            sink = f"{name}.{pin}"
            if len(bits) > 1:
                sink += f"[{len(bits)-1-i}]"
            output = sink in memory or drivers.get(bit.strip()) == sink
            if sink in memory:
                delay = memory.pop(sink)
            elif output:
                delay = wires.pop(bit.strip())
            elif sink in wires:
                delay = wires.pop(sink)
            else:
                continue
            wire = f"sdf_link_{len(insert)}"
            src, dst = (wire, bit) if output else (bit, wire)
            insert.append(f"wire {wire}; assign #({delay[0]},{delay[1]}) {dst} = {src} ;")
            bits[i] = wire
        expr = ",".join(bits)
        if len(bits) > 1:
            expr = "{" + expr + "}"
        return f".{pin}({expr})"

    if name in instances:
        expected, arcs = instances.pop(name)
        assert expected == kind
        args = [f".r_{a}_{b}({r}), .f_{a}_{b}({f})" for (a, b), (r, f) in arcs.items()]
        kind += " #(" + ", ".join(args) + ")"
    return f" {kind} {name} (" + re.sub(r"\.(\w+)\(([^)]*)\)", port, ports) + ");"


routed = re.sub(r"^ (\w+) (\w+) \((.*?)\);", instance, netlist.read_text(), flags=re.M | re.S)
assert not wires and not memory, (list(wires)[:10], list(memory)[:10])
assert not instances
start = re.search(r"^ \w+ \w+ \(", routed, flags=re.M).start()
Path("gate_level_netlist.v").write_text("`timescale 1ns/1ps\n"
                                     + routed[:start] + "\n".join(insert) + "\n" + routed[start:])
tb = Path("tb.v")
# Avoid multi-gigabyte traces. Only remove the dump block in the copy.
tb.write_text(re.sub(r'initial begin\s+\$dumpfile\(.*?\bend\b', "",
                     tb.read_text(), count=1, flags=re.S))
