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
                 "Recorded in demos/wire-to-code   \u00b7   RTL in simulation", 452)
    grey = "#46596d"

    fig.label(24, 98, f"1   On the wire: the memory chip answers {value}. It should be 80.", INK, 17, bold=True)
    left, middle, right = 84, 500, 776
    fig.box(middle, 112, right - middle, 104, "#fbeee4")
    scale = (middle - left) / SHOWN
    for name, top, edges in (("Data", 136, data["wires"][1]), ("Clock", 182, data["wires"][0])):
        fig.label(24, top + 17, name, TEAL, 15, bold=True)
        path = f"M{left} {top + 22 * (1 - edges[0][1])}"
        for clock, level in edges[1:]:
            path += f"H{left + scale * clock:.1f}V{top + 22 * (1 - level)}"
        fig.line(path + (f"H{right}" if name == "Clock" else f"H{middle}"), INK, 1.6)
    for clock, bit in data["bits"]:
        fig.label(left + scale * (clock + 100), 128, bit, AMBER, 15, "middle", True)
    centre = (middle + right) / 2
    fig.label(centre, 142, f"The chip holds the clock, for {data['held'] / 60e3:.0f} ms.", AMBER, 15, "middle", True)
    fig.label(centre, 164, "Meanwhile it halts the processor.", AMBER, 15, "middle")

    now, past = data["stacks"]
    for x, title, color, stack in ((24, "2   Now: who reads it?", BLUE, now),
                                   (412, "3   Before: who wrote it?", TEAL, past)):
        ours = next(k for k, (f, place) in enumerate(stack) if place.startswith("thermostat"))
        function, place = stack[ours]
        fig.label(x, 256, title, color, 17, bold=True)
        fig.box(x, 268, 364, 122, "#eef3f8")
        fig.label(x + 14, 294, f"{function}()", AMBER, 17, bold=True)
        fig.label(x + 350, 294, place, AMBER, 15, "end", True)
        fig.parts.append(f'<text x="{x + 14}" y="324" font-family="Consolas, Menlo, monospace" fill="{INK}" '
                         f'font-size="11.6">{escape(source(place))}</text>')
        fig.label(x + 14, 352, "called by main, and inside it", grey, 14)
        fig.label(x + 14, 374, " \u203a ".join(f for f, _ in stack[ours - 1:1:-1]), grey, 14)
    fig.line("M390 329H408M402 323L408 329L402 335", INK, 1.8)
    fig.label(24, 418, "GDB goes back from 2 to 3 with reverse-continue.", grey, 14)
    fig.label(412, 418, f"entries is {data['entries']}: the third entry in a log for two.", AMBER, 15, bold=True)
    fig.label(24, 440, "The program waits for the clock, so it cannot leave the call that moves the byte.", grey, 14)
    fig.save("wire-to-code")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        DATA.write_text(json.dumps(extract(Path(sys.argv[1])), separators=(",", ":")) + "\n", newline="\n")
    draw(json.loads(DATA.read_text()))
