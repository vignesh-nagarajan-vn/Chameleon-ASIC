"""One byte that waits on the wire, and the two call stacks behind it, from
demos/wire-to-code.

    python scripts/figures/wire_code.py [demos/wire-to-code/build/session]

With the folder of a recorded run, saves the edges of the last byte before the stop
and the two backtraces to wire_code.json first.
"""
import json
import re
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from art import Figure, INK, BLUE, TEAL, AMBER  # noqa: E402

DATA = Path(__file__).parent / "wire_code.json"
SHOWN = 5_700                           # clocks before the stop: the wrong byte
FIRMWARE = Path("demos/wire-to-code/fw")


def extract(folder):
    rows = [tuple(map(int, r.split())) for r in (folder / "lines.txt").read_text().splitlines()
            if re.fullmatch(r"\d+ \d+", r)]
    # The longest rest of the bus is the stop: GDB had the byte
    end = max(range(1, len(rows)), key=lambda k: rows[k][0] - rows[k - 1][0]) - 1
    stop, start = rows[end][0], rows[end][0] - SHOWN
    wires = []
    for bit in (2, 3):                  # clock and data on the side of the EEPROM
        level = [v for c, v in rows if c <= start][-1] >> bit & 1
        edges = [(0, level)]
        for clock, v in rows:
            if start < clock <= stop and v >> bit & 1 != level:
                level = v >> bit & 1
                edges.append((clock - start, level))
        wires.append(edges)
    # The bits of the byte: the data line at the last eight rising clocks
    rises = [k for k in range(1, end + 1) if rows[k][1] >> 2 & 1 and not rows[k - 1][1] >> 2 & 1][-8:]
    bits = [(rows[k][0] - start, rows[k][1] >> 3 & 1) for k in rises]
    text = (folder / "gdb.txt").read_text(encoding="utf-8")
    stacks = []
    for block in re.findall(r"^\+backtrace\n((?:#.*\n)+)", text, re.M):
        stacks.append(re.findall(r"^#\d+ +(?:0x\w+ in )?(\w+) \(.*\) at (\S+)$", block, re.M))
    entries = re.search(r"^\+print entries\n\$\d+ = (\d+)", text, re.M)
    return dict(wires=wires, bits=bits, held=rows[end + 1][0] - stop, stacks=stacks, entries=int(entries[1]))


def source(place):
    """The line of C at "thermostat.c:30", as it is in the file."""
    name, line = place.split(":")
    return (FIRMWARE / name).read_text(encoding="utf-8").splitlines()[int(line) - 1].strip()


def draw(data):
    value = int("".join(str(bit) for _, bit in data["bits"]), 2)
    fig = Figure(f"Which line of code wrote the {value}?",
                 "Recorded in demos/wire-to-code   \u00b7   RTL in simulation", 560)
    grey = "#46596d"

    fig.label(24, 104, f"1   On the wire: the memory chip answers {value}. It should be 80.", INK, 21, bold=True)
    left, middle, right = 100, 516, 776
    fig.box(middle, 120, right - middle, 116, "#fbeee4")
    scale = (middle - left) / SHOWN
    for name, top, edges in (("Data", 148, data["wires"][1]), ("Clock", 200, data["wires"][0])):
        fig.label(24, top + 19, name, TEAL, 20, bold=True)
        path = f"M{left} {top + 24 * (1 - edges[0][1])}"
        for clock, level in edges[1:]:
            path += f"H{left + scale * clock:.1f}V{top + 24 * (1 - level)}"
        fig.line(path + (f"H{right}" if name == "Clock" else f"H{middle}"), INK, 2)
    for clock, bit in data["bits"]:
        fig.label(left + scale * (clock + 100), 140, bit, AMBER, 19, "middle", True)
    centre = (middle + right) / 2
    fig.label(centre, 154, "The chip holds the clock,", AMBER, 19, "middle", True)
    fig.label(centre, 180, f"for {data['held'] / 60e3:.0f} ms. Both sides wait.", AMBER, 19, "middle")

    now, past = data["stacks"]
    for top, title, color, stack in ((280, "2   Now: {}() reads it", BLUE, now), (408, "3   Before: {}() wrote it", TEAL, past)):
        function, place = next((f, place) for f, place in stack if place.startswith("thermostat"))
        fig.label(24, top, title.format(function), color, 21, bold=True)
        fig.label(776, top, place, color, 21, "end", True)
        fig.box(24, top + 14, 752, 50, "#eef3f8")
        fig.parts.append(f'<text x="40" y="{top + 46}" font-family="Consolas, Menlo, monospace" fill="{INK}" '
                         f'font-size="22">{escape(source(place))}</text>')
    fig.line("M400 350V378M392 370L400 378L408 370", INK, 2.2)
    fig.label(420, 371, "GDB goes back: reverse-continue", grey, 19)
    fig.label(24, 508, f"entries is {data['entries']}: a third reading, in a log for two.", AMBER, 21, bold=True)
    fig.label(24, 538, "Right behind that log sits the limit.", AMBER, 21, bold=True)
    fig.save("wire-to-code")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        DATA.write_text(json.dumps(extract(Path(sys.argv[1])), separators=(",", ":")) + "\n", newline="\n")
    draw(json.loads(DATA.read_text()))
