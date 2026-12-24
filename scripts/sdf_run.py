"""Check the actual VVP delays, then run the registered chip tests."""
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chip_modules


TOTAL = Counter()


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


def run(name):
    """A test module, or one test of it as MODULE.TEST."""
    module, _, test = name.partition(".")
    log = Path(name + ".log")
    results = name + ".xml"
    command = ["make", "-s", "GATES=yes", "PDK_LIBS_REF=" + os.environ["PDK_LIBS_REF"],
               "COCOTB_RESULTS_FILE=" + results, "COCOTB_TEST_MODULES=" + module]
    if test:
        command.append("COCOTB_TEST_FILTER=" + test)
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
    # Tests marked RTL only are skipped here. They are listed, not counted.
    TOTAL.update(outcome(case) for case in cases)
    return bool(cases) and not (rc or violations or any(outcome(case) in ("FAILURE", "ERROR")
                                                        for case in cases))


if __name__ == "__main__":
    check_delays()
    # SDF_MODULES picks some of the chip test modules or tests, all by default.
    modules = os.environ.get("SDF_MODULES")
    modules = modules.split(",") if modules else chip_modules.base(Path("Makefile").read_text())
    jobs = min(len(modules), int(os.environ.get("SDF_JOBS") or 1))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(run, modules))
    print(f"{TOTAL['PASS']} passed, {TOTAL['FAILURE'] + TOTAL['ERROR']} failed, "
          f"{TOTAL['SKIPPED']} skipped", flush=True)
    raise SystemExit(0 if all(results) else 1)
