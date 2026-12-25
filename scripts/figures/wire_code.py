"""One byte that waits on the wire, and the two call stacks behind it, from
demos/wire-to-code.

    python scripts/figures/wire_code.py [demos/wire-to-code/build/session]

With the folder of a recorded run, saves the clock edges before the stop and the
two backtraces to wire_code.json first.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from art import Figure, INK, BLUE, TEAL, AMBER  # noqa: E402

DATA = Path(__file__).parent / "wire_code.json"
SHOWN = 36_000                          # clocks before the stop


def extract(folder):
    rows = [tuple(map(int, r.split())) for r in (folder / "lines.txt").read_text().splitlines()
            if re.fullmatch(r"\d+ \d+", r)]
    # The longest rest of the bus is the stop: GDB had the byte
    end = max(range(1, len(rows)), key=lambda k: rows[k][0] - rows[k - 1][0]) - 1
    stop, start = rows[end][0], rows[end][0] - SHOWN
    clocks = []
    for bit in (0, 2):
        level, edges = [v for c, v in rows if c <= start][-1] >> bit & 1, []
        edges.append((0, level))
        for clock, v in rows:
            if start < clock <= stop and v >> bit & 1 != level:
                level = v >> bit & 1
                edges.append((clock - start, level))
        clocks.append(edges)
    text = (folder / "gdb.txt").read_text(encoding="utf-8")
    stacks = []
    for block in re.findall(r"^\+backtrace\n((?:#.*\n)+)", text, re.M):
        stacks.append(re.findall(r"^#\d+ +(?:0x\w+ in )?(\w+) \(.*\) at (\S+)$", block, re.M))
    past = re.search(r"in the past, byte (\d+) of (\d+)", text)
    return dict(clocks=clocks, held=rows[end + 1][0] - stop, stacks=stacks, bytes=[int(n) for n in past.groups()])


def draw(data):
    fig = Figure("From a byte on the wire to the line of C",
                 "Recorded in demos/wire-to-code   ·   RTL in simulation   ·   one chip on the bus and on the "
                 "debug port", 392)
    left, middle, right = 176, 470, 776
    fig.box(middle, 78, right - middle, 104, "#fbeee4")
    for name, top, color, edges in (("Clock, program side", 92, BLUE, data["clocks"][0]),
                                    ("Clock, EEPROM side", 144, TEAL, data["clocks"][1])):
        fig.label(24, top + 16, name, color, 15, bold=True)
        path = f"M{left} {top + 22 * (1 - edges[0][1])}"
        for clock, level in edges[1:]:
            path += f"H{left + (middle - left) * clock / SHOWN:.1f}V{top + 22 * (1 - level)}"
        fig.line(path + f"H{right}", INK, 1.2)
    centre = (middle + right) / 2
    fig.label(centre, 102, f"The chip holds both clocks low for {data['held'] / 60e3:.0f} ms.", AMBER, 14, "middle", True)
    fig.label(centre, 134, "Meanwhile it halts the processor over JTAG", AMBER, 14, "middle")
    fig.label(centre, 154, "and reads its registers and its stack.", AMBER, 14, "middle")

    now, past = data["stacks"]
    at, last = data["bytes"]
    for x, title, color, stack in ((412, f"Now, byte {last}: who reads the wrong limit?", BLUE, now),
                                   (24, f"The past, byte {at}: who wrote it?", TEAL, past)):
        fig.label(x, 222, title, color, 15, bold=True)
        fig.box(x, 232, 364, 112, "#eef3f8")
        for k, (function, place) in enumerate(stack[::-1][:4]):
            mine = place.startswith("thermostat") and function != "main"
            fig.label(x + 14 + 16 * k, 256 + 25 * k, function, AMBER if mine else INK, 15, bold=mine)
            fig.label(x + 350, 256 + 25 * k, place, AMBER if mine else "#46596d", 15, "end", mine)
    fig.line("M406 288H394M400 282L394 288L400 294", INK, 1.6)
    fig.label(24, 372, "The program waits for the clock, so it cannot leave the call that moves the byte. "
              "GDB gets to the past with reverse-continue.", "#46596d", 13)
    fig.save("wire-to-code")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        DATA.write_text(json.dumps(extract(Path(sys.argv[1])), separators=(",", ":")) + "\n", newline="\n")
    draw(json.loads(DATA.read_text()))
