"""The transfer that GDB stops in demos/breakpoints, on both sides of the chip.

    python scripts/figures/breakpoint.py [demos/breakpoints/build/lines.txt]

With a recording of the demo, saves the edited transfer to breakpoint.json
first. Every edge and every label comes from the recorded lines; long pauses
are cut out and marked with their length.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from art import Figure, INK, BLUE, TEAL, AMBER  # noqa: E402

DATA = Path(__file__).parent / "breakpoint.json"
CLOCKS_PER_US = 60


def bytes_on(changes, shift):
    """[(first clock, last clock, value, acked)] of one bus, and the clocks of
    its STARTs and STOPs."""
    out, marks, bits, prev = [], [], [], 3
    for clock, lines in changes:
        now = lines >> shift & 3                    # bit 0 SCL, bit 1 SDA
        if now & prev & 1 and (now ^ prev) & 2:
            marks.append((clock, "STOP" if now & 2 else "START"))
            bits = []
        elif now & 1 and not prev & 1:
            bits.append((clock, now >> 1))
            if len(bits) == 9:
                value = sum(b << (7 - i) for i, (_, b) in enumerate(bits[:8]))
                out.append((bits[0][0], clock, value, not bits[8][1]))
                bits = []
        prev = now
    return out, marks


def extract(path):
    """The transfer whose first data byte is 91 upstream and 21 downstream."""
    changes = [(int(c), int(v) & 15) for c, v in map(str.split, open(path))]
    changes = changes[:1] + [b for a, b in zip(changes, changes[1:]) if a[1] != b[1]]
    transfer = []
    for k, (clock, lines) in enumerate(changes):
        transfer.append((clock, lines))
        quiet = k + 1 == len(changes) or changes[k + 1][0] - clock > 2000
        if lines == 15 and quiet:
            up, down = bytes_on(transfer, 0)[0], bytes_on(transfer, 2)[0]
            if any(b[2] == 91 for b in up) and any(b[2] == 21 for b in down):
                first = transfer[0][0]
                return [(c - first, v) for c, v in transfer]
            transfer = [(clock, lines)]
    raise SystemExit("no transfer with the edit in " + path)


def draw(changes):
    up, up_marks = bytes_on(changes, 0)
    down, down_marks = bytes_on(changes, 2)
    start = [c for c, m in up_marks if m == "START"][1] - 500       # the read half
    changes = [c for c in changes if c[0] >= start]
    # Clocks to pixels, with the pauses cut out.
    x, at, places, pauses = 0.0, start, {}, []
    for clock, _ in changes:
        gap = clock - at
        if gap > 20_000:
            pauses.append((x, gap))
            x += 2600
        else:
            x += gap
        places[clock], at = x, clock
    scale = 640 / x
    px = {c: 136 + v * scale for c, v in places.items()}

    fig = Figure("One read, seen from both sides of the chip",
                 "Recorded in demos/breakpoints   ·   RTL in simulation   ·   Linux reads the "
                 "sensor, GDB holds the bus", 330)
    for left, gap in pauses:
        a, b = 136 + left * scale, 136 + (left + 2600) * scale
        fig.box(a, 78, b - a, 206, "#fbeee4")
        fig.label((a + b) / 2, 300, f"{gap / CLOCKS_PER_US / 1000:.1f} ms", AMBER, 13, "middle", True)
    rows = (("Linux", 0, 96, BLUE, up), ("Sensor", 2, 200, TEAL, down))
    for name, shift, top, color, decoded in rows:
        fig.label(24, top + 37, name, color, 15, bold=True)
        for bit, (label, y) in enumerate((("SCL", top + 8), ("SDA", top + 38))):
            fig.label(124, y + 14, label, size=13, anchor="end")
            level = changes[0][1] >> shift + bit & 1
            path = f"M136 {y + 18 * (1 - level)}"
            for clock, lines in changes[1:]:
                now = lines >> shift + bit & 1
                if now != level:
                    path += f"H{px[clock]:.1f}V{y + 18 * (1 - now)}"
                    level = now
            fig.line(path + "H776", INK, 1.4)
        for first, last, value, _ in decoded:
            if first < start:
                continue
            address = value >> 1 == 0x48
            text = "0x48, read" if address else str(value)
            edited = not address and value in (21, 91) and first == [
                b for b in decoded if b[0] >= start][1][0]
            fig.label((px[first] + px[last]) / 2, top + 76, text,
                      AMBER if edited else color, 17 if edited else 13, "middle", True)
    fig.label(136, 320, "Shaded: GDB has the bus. Both clocks are low, and both sides wait.",
              "#46596d", 13)
    fig.save("breakpoint")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        DATA.write_text(json.dumps(extract(sys.argv[1]), separators=(",", ":")) + "\n", newline="\n")
    draw([tuple(c) for c in json.loads(DATA.read_text())])
