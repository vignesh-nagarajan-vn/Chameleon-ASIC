"""Summarize Verilator's line-only LCOV and raw per-direction toggle counters."""
import hashlib
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET


def line_hits(info, rtl):
    hits = {}
    keep = False
    for record in info.read_text().splitlines():
        if record.startswith("SF:"):
            keep = Path(record[3:]).samefile(rtl)
        elif keep and record.startswith("DA:"):
            number, count, *_ = record[3:].split(",")
            hits[int(number)] = int(count)
    return hits


def toggles(data, rtl):
    # Each Verilator coverage record is a string of \x01key\x02value fields
    # followed by the hit count. LCOV collapses individual bit directions.
    counts = []
    for record in data.read_text().splitlines():
        if not record.startswith("C '"):
            continue
        encoded, count = record[3:].rsplit("' ", 1)
        fields = dict(item.split("\x02", 1) for item in encoded.split("\x01") if item)
        if fields["page"].startswith("v_toggle/") and Path(fields["f"]).name == rtl.name:
            counts.append(int(count))
    return counts


def ranges(misses):
    result = []
    for n in sorted(misses):
        if result and result[-1][1] == n - 1:
            result[-1][1] = n
        else:
            result.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in result)


def summary(build):
    rtl = Path("../src/chameleon.v")
    results = ET.parse(build / "results.xml")
    tests = results.findall(".//testcase")
    if not tests or any(t.find("skipped") is not None for t in tests):
        raise SystemExit("Expected a nonempty suite with no skipped tests")
    lines = line_hits(build / "lines.info", rtl)
    directions = toggles(build / "coverage.dat", rtl)
    version = subprocess.check_output(["verilator", "--version"], text=True).strip()
    print("Chip tests on src/chameleon.v")
    print(version)
    print("RTL SHA-256", hashlib.sha256(rtl.read_bytes()).hexdigest())
    print(f"{len(tests)} tests passed. Counts include reset. SRAM model and testbench excluded.\n")
    for label, counts in [("Lines", lines.values()), ("Toggle directions", directions)]:
        if not counts:
            raise SystemExit(f"No coverage for {label}")
        hit = sum(n > 0 for n in counts)
        print(f"{label:20} {hit:7} / {len(counts):7}   {100 * hit / len(counts):6.2f}%")
    print("\nLines with no hits in the line-only LCOV export")
    print(ranges(n for n, count in lines.items() if not count) or "None")


if __name__ == "__main__":
    summary(Path(sys.argv[1]))
