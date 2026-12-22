"""Summarize Verilator's line-only LCOV and raw toggle counters.

    python coverage_report.py BUILD      (run by scripts/coverage.sh)

Lines that no test hits are looked up in docs/coverage/classified.json, one
entry per line range:

    lines   [first, last] in src/chameleon.v
    text    those lines, stripped: checked against the file
    what    the hardware they belong to
    class   "test":   reachable; "by" names the test added to hit it
            "proof":  unreachable; "task" names the formal task and "bound"
                      is null for an unbounded proof or its depth in clocks
            "reason": unreachable; "reason" gives the argument

Line numbers mean nothing after src/chameleon.v changes, so the file holds
the SHA-256 of the RTL it describes and the report stops when it differs. An
entry that claims a line cannot be reached also stops the report when a test
hits that line. Justified lines are counted apart from hit lines, and
bounded proofs apart from unbounded ones.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

CLASSIFIED = Path("../docs/coverage/classified.json")
# Needs a checkout of the demo board SDK (host-interface.md section 5).
MAY_SKIP = {"board_real_sdk"}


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


def toggle_bits(data, rtl):
    """{bit: [hits per point]}. Each Verilator coverage record is a string of
    \\x01key\\x02value fields followed by the hit count. Verilator 5.055 keeps
    two points per bit (`sig[3]:0->1` and `sig[3]:1->0`), 5.038 kept one."""
    bits = {}
    for record in data.read_text().splitlines():
        if not record.startswith("C '"):
            continue
        encoded, count = record[3:].rsplit("' ", 1)
        fields = dict(item.split("\x02", 1) for item in encoded.split("\x01") if item)
        if fields["page"].startswith("v_toggle/") and Path(fields["f"]).name == rtl.name:
            bits.setdefault(fields["o"].split(":")[0], []).append(int(count))
    return bits


def ranges(misses):
    result = []
    for n in sorted(misses):
        if result and result[-1][1] == n - 1:
            result[-1][1] = n
        else:
            result.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in result)


def classified(path, rtl):
    """{line: entry} of the classification file; stops if it is stale."""
    data = json.loads(path.read_text())
    digest = hashlib.sha256(rtl.read_bytes()).hexdigest()
    if data["rtl_sha256"] != digest:
        raise SystemExit(
            f"{path} describes src/chameleon.v {data['rtl_sha256'][:12]}, but the file is "
            f"{digest[:12]}. Classify the uncovered lines again.")
    source = rtl.read_text().splitlines()
    entries = {}
    for entry in data["entries"]:
        first, last = entry["lines"]
        where = f"{path} lines {first}-{last}"
        needed = {"test": "by", "proof": "task", "reason": "reason"}.get(entry["class"])
        if needed is None or not entry.get(needed):
            raise SystemExit(f"{where}: class {entry['class']!r} without its field")
        if entry["class"] == "proof" and "bound" not in entry:
            raise SystemExit(f"{where}: a proof must state its bound (null: unbounded)")
        if [line.strip() for line in source[first - 1:last]] != entry["text"]:
            raise SystemExit(f"{where}: the text differs from src/chameleon.v")
        for n in range(first, last + 1):
            if n in entries:
                raise SystemExit(f"{where}: line {n} has two entries")
            entries[n] = entry
    return entries


def split_misses(lines, entries):
    """The missed lines by the class that explains them."""
    groups = {"proof": [], "bounded": [], "reason": [], "unexplained": []}
    for n, count in lines.items():
        kind = entries[n]["class"] if n in entries else None
        if count:
            if kind in ("proof", "reason"):
                raise SystemExit(f"Line {n} was hit, but it is classified as unreachable "
                                 f"({kind}): that claim is wrong")
        elif kind == "proof":
            groups["proof" if entries[n]["bound"] is None else "bounded"].append(n)
        elif kind == "reason":
            groups["reason"].append(n)
        else:
            # Includes a line whose named test no longer reaches it.
            groups["unexplained"].append(n)
    return groups


def summary(build):
    rtl = Path("../src/chameleon.v")
    tests = [t for xml in sorted((build / "results").glob("*.xml"))
             for t in ET.parse(xml).findall(".//testcase")]
    skipped = {t.get("name") for t in tests if t.find("skipped") is not None}
    tests = [t for t in tests if t.find("skipped") is None]
    if not tests or skipped - MAY_SKIP:
        raise SystemExit(f"Expected a nonempty suite, skipped: {sorted(skipped)}")
    lines = line_hits(build / "lines.info", rtl)
    bits = toggle_bits(build / "coverage.dat", rtl)
    entries = classified(CLASSIFIED, rtl)
    groups = split_misses(lines, entries)
    version = subprocess.check_output(["verilator", "--version"], text=True).strip()
    print("Chip tests on src/chameleon.v")
    print(version)
    print("RTL SHA-256", hashlib.sha256(rtl.read_bytes()).hexdigest())
    print(f"{len(tests)} tests passed. Counts include reset. SRAM model and testbench excluded.\n")
    for label, counts in [
            ("Lines", lines.values()),
            ("Toggle directions", [n for points in bits.values() for n in points]),
            ("Bits, either way", [max(points) for points in bits.values()])]:
        if not counts:
            raise SystemExit(f"No coverage for {label}")
        hit = sum(n > 0 for n in counts)
        print(f"{label:20} {hit:7} / {len(counts):7}   {100 * hit / len(counts):6.2f}%")
    print("\nLines not hit, by docs/coverage/classified.json (not counted as hit above)")
    for key, label in [("proof", "unreachable, unbounded proof"),
                       ("bounded", "not reached within a bounded proof"),
                       ("reason", "unreachable, written reason"),
                       ("unexplained", "unexplained")]:
        print(f"  {label:36} {len(groups[key]):5}   {ranges(groups[key])}".rstrip())


if __name__ == "__main__":
    summary(Path(sys.argv[1]))
