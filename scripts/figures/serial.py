"""The command that GDB changes in demos/serial-break, before and after the chip.

    python scripts/figures/serial.py [demos/serial-break/build/gdb/lines.txt]

With a recording of the demo, saves the two lines around the edited command to
serial.json first. Every edge comes from the recording, and every letter is
decoded from the edges. Rests are cut short and marked with their length.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from art import Figure, INK, BLUE, TEAL, AMBER  # noqa: E402

DATA = Path(__file__).parent / "serial.json"
BIT = 60e6 / 115200
CUT, REST = 1500, 6500                  # clocks: a longer rest is drawn this long


def letters(edges):
    """[(first clock, last clock, letter)] from the edges [(clock, level)]."""
    out, free = [], 0
    for clock, level in edges:
        if level or clock < free:
            continue
        value = 0
        for k in range(8):
            at = clock + (k + 1.5) * BIT
            value |= [v for c, v in edges if c <= at][-1] << k
        free = clock + 9.4 * BIT
        out.append((clock, clock + 10 * BIT, chr(value)))
    return out


def extract(path):
    """Both lines from the first letter of the command that differs."""
    rows = [(int(c), int(v)) for c, v in map(str.split, open(path))]
    first = next(k for k, (_, v) in enumerate(rows) if v >> 4 & 3 == 3)
    lines = []
    for bit in (4, 5):
        level, edges = 1, [(rows[first][0], 1)]
        for clock, v in rows[first:]:
            if v >> bit & 1 != level:
                level = v >> bit & 1
                edges.append((clock, level))
        lines.append(edges)
    texts = [letters(edges) for edges in lines]
    here = next(k for k, (a, b) in enumerate(zip(*texts)) if a[2] != b[2])
    start = texts[0][here][0]
    size = "".join(t[2] for t in texts[0][here:]).index("\n") + 1
    ends = [t[here + size - 1][1] for t in texts]
    return [[[0, 1]] + [[c - start, v] for c, v in edges if start <= c < end]
            for edges, end in zip(lines, ends)]


def draw(lines):
    texts = [letters(edges) for edges in lines]
    clocks = sorted({c for edges in lines for c, _ in edges} | {int(t[-1][1]) for t in texts})
    x, at, places, rests = 0.0, 0, {}, []
    for clock in clocks:
        gap = clock - at
        if gap > 9 * BIT + CUT:
            rests.append((x, gap))
            gap = REST
        x += gap
        places[clock], at = x, clock
    left, scale = 136, 640 / x
    px = {c: left + v * scale for c, v in places.items()}

    def pixel(clock):
        before = max(c for c in clocks if c <= clock)
        return px[before] + (clock - before) * scale

    fig = Figure("One command, before and after the chip",
                 "Recorded in demos/serial-break   ·   RTL in simulation   ·   GDB holds the line "
                 "three times", 262)
    for start, gap in rests:
        a, b = left + start * scale, left + (start + REST) * scale
        fig.box(a, 76, b - a, 140, "#fbeee4")
        fig.label((a + b) / 2, 234, f"{gap / 60e3:.1f} ms", AMBER, 12, "middle", True)
    for name, top, color, edges, text, other in (("Laptop sends", 88, BLUE, lines[0], *texts),
                                                 ("Server gets", 160, TEAL, lines[1], *texts[::-1])):
        fig.label(24, top + 15, name, color, 15, bold=True)
        path = f"M{left} {top}"
        for clock, level in edges[1:]:
            path += f"H{px[clock]:.1f}V{top + 18 * (1 - level)}"
        fig.line(path + "H776", INK, 1.2)
        for (first, last, letter), (*_, was) in zip(text, other):
            fig.label((pixel(first) + pixel(last)) / 2, top + 42,
                      {"\n": "\u21b5", " ": "\u00b7"}.get(letter, letter),
                      AMBER if letter != was else color, 19 if letter != was else 15, "middle", True)
    fig.label(left, 254, "Shaded: the line rests. What has not passed yet waits in the chip, and GDB can change it.",
              "#46596d", 13)
    fig.save("serial")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        DATA.write_text(json.dumps(extract(sys.argv[1]), separators=(",", ":")) + "\n", newline="\n")
    draw(json.loads(DATA.read_text()))
