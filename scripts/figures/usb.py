"""The Enter key that GDB holds in demos/usb-break, before and after the chip.

    python scripts/figures/usb.py [demos/usb-break/build/gdb/lines.txt]

With a recording of the demo, saves the packets around the held report to
usb.json first. They are decoded from the edges on the two cables, and each is
drawn where it was.
"""
import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[2] / "demos" / "usb")]
from art import Figure, INK, BLUE, TEAL, AMBER  # noqa: E402
from usbsim import link  # noqa: E402

DATA = Path(__file__).parent / "usb.json"
BIT = 40                                # clocks at 1.5 Mbit/s
STATES = {0: link.SE0, 1: link.J, 2: link.K}
ENTER, CTRL_C = "00 00 28 00 00 00 00 00", "01 00 06 00 00 00 00 00"


def packets(rows, shift):
    """[first clock, last clock, packet] of one cable; D- is the lower line."""
    out, symbols, level, since, first = [], [], None, 0, 0
    for clock, lines in rows:
        now = lines >> shift & 3
        if now == level:
            continue
        if level == 0:                  # an end of packet is over
            if symbols:
                packet, error = link.decode(symbols + [link.SE0] * 2 + [link.J])
                if packet and not error:
                    out.append([first, clock, link.PID_NAMES[packet[0]],
                                " ".join("%02x" % b for b in link.payload(packet))
                                if packet[0] in link.DATA else ""])
            symbols = []
        elif level is not None and (symbols or level == 2):
            first = first if symbols else since
            symbols += [STATES[level]] * round((clock - since) / BIT)
        level, since = now, clock
    return out


def extract(path):
    rows = [tuple(map(int, row.split())) for row in open(path)]
    keyboard, computer = packets(rows, 2), packets(rows, 0)
    start = next(a for a, _, _, data in keyboard if data == ENTER) - 3300
    end = next(b for _, b, _, data in computer if data == CTRL_C) + 5500
    return [[[a - start, b - start, *rest] for a, b, *rest in cable if start <= a and b <= end]
            for cable in (keyboard, computer)]


def draw(cables):
    left, right = 136, 780
    scale = (right - left) / max(p[1] for cable in cables for p in cable)
    fig = Figure("One key, before and after the chip",
                 "Recorded in demos/usb-break   \u00b7   RTL in simulation   \u00b7   GDB holds the "
                 "report and changes it", 270)
    held = next(b for (_, b, kind, _), (*_, data) in zip(cables[0][1:], cables[0]) if data == ENTER)
    freed = next(a for a, _, _, data in cables[1] if data == CTRL_C)
    a, b = left + held * scale, left + freed * scale
    fig.box(a, 74, b - a, 136, "#fbeee4")
    fig.label((a + b) / 2, 92, f"the chip has it: {(freed - held) / 60e3:.2f} ms", AMBER, 13, "middle", True)
    colors = {"IN": "#9fb0c3", "NAK": AMBER, "ACK": INK}
    names = {ENTER: "Enter", CTRL_C: "Ctrl+C"}
    for name, top, color, cable in (("Keyboard side", 104, BLUE, cables[0]),
                                    ("Linux side", 164, TEAL, cables[1])):
        fig.label(24, top + 17, name, color, 15, bold=True)
        fig.line(f"M{left} {top + 24}H{right}", "#c9d3de", 1)
        for first, last, kind, data in cable:
            x, width = left + first * scale, (last - first) * scale
            fig.box(x, top, width, 24, colors.get(kind, color))
            if data in names:
                fig.label(x + width / 2, top + 42, names[data], color, 15, "middle", True)
                fig.label(x + width / 2, top + 16, "report", "white", 12, "middle")
    x = left
    for color, words in (("#9fb0c3", "IN: anything new?"), (AMBER, "NAK: not yet, ask again"),
                         (INK, "ACK: got it")):
        fig.box(x, 232, 12, 12, color)
        fig.label(x + 18, 243, words, "#46596d", 13)
        x += 34 + 7.2 * len(words)
    fig.save("usb")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        DATA.write_text(json.dumps(extract(sys.argv[1]), separators=(",", ":")) + "\n", newline="\n")
    draw(json.loads(DATA.read_text()))
