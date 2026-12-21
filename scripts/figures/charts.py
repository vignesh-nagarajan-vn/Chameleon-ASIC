"""Evidence from synthesis, hardening, mutation and git."""
import csv
import os
import re
import subprocess
import sys
from pathlib import Path

from art import Figure, BLUE, AMBER, TEAL


def chart(name, title, note, rows, fmt):
    low = min(0, min(v for _, v in rows))
    high = max(0, max(v for _, v in rows))
    scale = 380 / (high - low)
    origin = 285 - scale * low
    fig = Figure(title, note, 95 + 42 * len(rows))
    for i, (label, value) in enumerate(rows):
        y = 84 + i * 42
        fig.label(24, y+16, label)
        fig.box(285, y, 380, 20, "#eff3f7")
        fig.box(min(origin, origin+value*scale), y, abs(value*scale), 20,
                AMBER if value < 0 else (TEAL if i % 2 else BLUE))
        fig.label(772, y+16, format(value, fmt), anchor="end", bold=True)
    fig.save(name)


metrics = dict(csv.reader((Path(sys.argv[1]) / "metrics.csv").open()))
slacks = []
for k in sorted(metrics):
    if k.startswith("timing__setup__ws__corner:"):
        corner = k.split(":")[1]
        for check in ["setup", "hold"]:
            slacks.append((corner + "  /  " + check,
                           float(metrics[f"timing__{check}__ws__corner:{corner}"])))
chart("timing", "Worst slack by corner   /   ns", "LibreLane   ·   final/metrics.csv   ·   negative values signal a violation",
      slacks, "+.3f")

areas = []
for key, name in [("top", "Top"), ("chip", "Chip"), ("engine_block", "Engine block"),
                  ("engine_fifo", "One FIFO")]:
    report = Path(f"docs/area/{key}.txt").read_text()
    areas.append((name, float(re.search(r"Chip area for module .*: ([\d.]+)", report)[1])))
chart("area", "Mapped cell area   /   µm²",
      "Yosys   ·   separate synthesis runs with overlapping blocks   ·   do not sum", areas, ",.1f")

report = Path("docs/mutation.md").read_text()
killed, total = map(int, re.search(r"Killed (\d+) of (\d+)", report).groups())
fig = Figure("Mutation score   /   engine block",
             "Lockstep   ·   a failed test or timeout counts as a kill", 186)
split = round(750 * killed / total)
fig.box(24, 85, split, 32, TEAL)
fig.box(24 + split, 85, 750 - split, 32, AMBER)
fig.label(24, 149, f"{killed} of {total} killed   ({killed / total:.1%})", TEAL, 17, bold=True)
fig.label(774, 149, f"{total-killed} survived", AMBER, 17, "end", True)
fig.save("mutation")


summary = Path("docs/coverage/summary.txt")
if summary.exists():
    rows = re.findall(r"^(Lines|Toggle directions)\s+(\d+)\s*/\s*(\d+)", summary.read_text(), re.M)
    if len(rows) != 2:
        raise ValueError("Expected line and toggle counts in coverage summary")
    fig = Figure("RTL coverage", "Verilator   ·   exercised points / total points", 190)
    for i, (label, hit, total) in enumerate(rows):
        y = 84 + 42*i
        fraction = int(hit)/int(total)
        fig.label(24, y+16, f"{label}   {hit} / {total}")
        fig.box(325, y, 350, 20, "#eff3f7")
        fig.box(325, y, 350*fraction, 20, TEAL if i else BLUE)
        fig.label(772, y+16, f"{fraction:.2%}", anchor="end", bold=True)
    fig.save("coverage")


def git(*args):
    return subprocess.check_output([os.environ.get("FIGURES_GIT", "git"), *args], text=True)


fmt = "--format=%h %ai"
freeze = git("log", "-1", fmt, "rtl-freeze").strip()
history = git("log", "--reverse", fmt, "--name-only", "rtl-freeze..HEAD", "--", "programs/")
entries = [(freeze, "rtl-freeze")]
for line in history.splitlines():
    if line.startswith("programs/"):
        entries[-1][1].add(line.split("/")[1])
    elif line:
        entries.append((line, set()))
fig = Figure("Firmware history   /   first freeze",
             "Commits touching programs/ after the tag   ·   author time with UTC offset   ·   rows in git order",
             96 + len(entries)*40)
for i, (commit, dirs) in enumerate(entries):
    rev, stamp = commit.split(" ", 1)
    y = 94 + 40*i
    fig.box(32, y-5, 2, 40 if i+1 < len(entries) else 0, "#bdcad4")
    fig.box(27, y-11, 12, 12, TEAL if i else AMBER)
    fig.label(58, y, stamp)
    fig.label(318, y, rev, BLUE)
    fig.label(430, y, ", ".join(sorted(dirs)) if i else dirs, bold=True)
fig.save("timeline")
