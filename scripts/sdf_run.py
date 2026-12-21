"""Check the actual VVP delays, then run the registered chip tests."""
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def check_delays():
    paths = re.compile(r"^ +L_\w+ \((\d+),(\d+),")
    links = re.compile(r"^L_\w+ \.delay 1 \((\d+),(\d+),")
    actual = {"cells": Counter(), "links": Counter()}
    with open("sim_build/gl/sim.vvp") as binary:
        for line in binary:
            for name, pattern in (("cells", paths), ("links", links)):
                if match := pattern.match(line):
                    actual[name][tuple(map(int, match.groups()))] += 1
    for name, arcs in json.loads(Path("delays.json").read_text()).items():
        expected = Counter((round(1000*r), round(1000*f)) for r, f in arcs)
        if actual[name] != expected:
            raise RuntimeError(f"VVP {name} delays disagree with SDF, "
                               f"missing {(expected - actual[name]).most_common(3)}, "
                               f"extra {(actual[name] - expected).most_common(3)}")
        print(f"Verified {len(arcs)} elaborated {name} delays", flush=True)


def outcome(case):
    return next((tag.upper() for tag in ("failure", "error", "skipped")
                 if case.find(tag) is not None), "PASS")


def run(group):
    modules = ",".join(group)
    name = group[0]
    log = Path(name + ".log")
    results = name + ".xml"
    command = ["make", "-s", "GATES=yes", "PDK_LIBS_REF=" + os.environ["PDK_LIBS_REF"],
               "COCOTB_RESULTS_FILE=" + results, "COCOTB_TEST_MODULES=" + modules]
    with log.open("w") as stream:
        rc = subprocess.call(command, stdout=stream, stderr=subprocess.STDOUT)
    text = log.read_text()
    violations = re.findall(r"(?im)^.*(?:timing violation|SDF ERROR|SDF WARNING).*$", text)
    if not Path(results).exists():
        print(text[-1600:], flush=True)
        return False
    cases = ET.parse(results).findall(".//testcase")
    for case in cases:
        print(case.get("classname"), case.get("name"),
              outcome(case), flush=True)
    print(f"{log}: {len(violations)} simulator timing or SDF diagnostics", flush=True)
    return bool(cases) and not (rc or violations or any(outcome(case) != "PASS" for case in cases))


if __name__ == "__main__":
    check_delays()
    modules = re.search(r"^COCOTB_TEST_MODULES\s*=\s*(.+)$",
                        Path("Makefile").read_text(), re.M)[1].strip().split(",")
    jobs = min(len(modules), int(os.environ.get("SDF_JOBS") or 1))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(run, [modules[i::jobs] for i in range(jobs)]))
    raise SystemExit(0 if all(results) else 1)
