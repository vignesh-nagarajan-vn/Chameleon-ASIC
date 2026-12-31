"""The idea in one picture: today the wire and the code are two worlds, and the chip joins them.

    python scripts/figures/byte_to_code.py

The signal is the recorded byte of wire_code.json, and the line is the one that GDB named there.
The gray bars stand for code and are not measured. The colors are variables with a light and a
dark value, so the figure follows the system on GitHub and the switch of the website, where
playground/frame.py puts the two halves into the page without the block of colors.
"""
import json
from pathlib import Path

DATA = json.loads((Path(__file__).parent / "wire_code.json").read_text())
OUT = Path("docs/images/byte-to-code.svg")
SHOWN = 5_700
LIGHT = "--paper:#fff;--ink:#15181c;--muted:#59616b;--line:#d5dade;--faint:#f3f5f7;--hit:#c2410c;--wash:#fdeee3"
DARK = "--paper:#101317;--ink:#eceff2;--muted:#9aa3ad;--line:#343b43;--faint:#1a1f25;--hit:#ff8a4c;--wash:#3a2113"

value = int("".join(str(bit) for _, bit in DATA["bits"]), 2)
place = next(p for _, p in DATA["stacks"][1] if p.startswith("thermostat"))
name, line = place.split(":")


def text(x, y, words, size=25, color="ink", anchor="start", bold=False):
    return (f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="var(--{color})"'
            f'{" font-weight=\"700\"" if bold else ""}>{words}</text>')


def side(x, joined):
    """One half, 352 wide: the wire above, the code below, and what is between them."""
    main = "hit" if joined else "muted"
    out = [text(x, 48, "From Byte to Code" if joined else "Today", 22, main, bold=True),
           text(x, 84, "Which line put it there?" if joined else "What is on the wire?", 28, bold=True)]
    # the wire
    out.append(f'<rect x="{x}" y="108" width="352" height="112" rx="9" fill="var(--faint)" stroke="var(--line)"/>')
    out.append(text(x + 16, 139, "The wire", 21, "muted"))
    left, right, top = x + 16, x + 232, 162
    path = f"M{left} {top + 30 * (1 - DATA['wires'][1][0][1])}"
    for clock, level in DATA["wires"][1][1:]:
        path += f"H{left + (right - left) * clock / SHOWN:.1f}V{top + 30 * (1 - level)}"
    if joined:
        out.append(f'<path d="M{right} 109H{x + 343}Q{x + 351} 109 {x + 351} 117V211Q{x + 351} 219 {x + 343} 219H{right}Z" fill="var(--wash)"/>')
    out.append(f'<path d="{path}H{right + (104 if joined else 0)}" fill="none" stroke="var(--ink)" stroke-width="2.5"/>')
    out.append(text(x + 292, 152, value, 40, "hit", "middle", True))
    if joined:
        out.append(text(x + 292, 206, "held", 22, "hit", "middle", True))
    else:
        out.append(text(x + 292, 194, "not 80", 22, "muted", "middle"))
    # between the two
    if joined:
        out.append(f'<path d="M{x + 176} 220V256M{x + 176} 312V348" stroke="var(--hit)" stroke-width="5"/>')
        out.append(f'<path d="M{x + 166} 339L{x + 176} 351L{x + 186} 339" fill="none" stroke="var(--hit)" stroke-width="5"/>')
        out.append(text(x + 194, 338, "back to the write", 20, "muted"))
        out.append(f'<rect x="{x + 66}" y="256" width="220" height="56" rx="9" fill="var(--hit)"/>')
        out.append(text(x + 176, 293, "Chameleon", 26, "paper", "middle", True))
    else:
        out.append(f'<path d="M{x + 176} 224V252M{x + 176} 318V346" stroke="var(--muted)" stroke-width="3" stroke-dasharray="3 7"/>')
        out.append(text(x + 176, 280, "a person guesses,", 23, "muted", "middle"))
        out.append(text(x + 176, 308, "adds a print, tries again", 23, "muted", "middle"))
    # the code
    out.append(f'<rect x="{x}" y="352" width="352" height="160" rx="9" fill="var(--faint)" stroke="var(--line)"/>')
    out.append(text(x + 16, 384, "The code", 21, "muted"))
    for k, (indent, width) in enumerate(((0, 190), (26, 232), (26, 168), (0, 60))):
        y = 398 + 27 * k
        if joined and k == 1:
            out.append(f'<rect x="{x + 1}" y="{y - 4}" width="350" height="32" fill="var(--wash)"/>')
            out.append(text(x + 16, y + 20, f"{name}, line {line}", 24, "hit", bold=True))
        else:
            out.append(f'<rect x="{x + 16 + indent}" y="{y + 6}" width="{width}" height="11" rx="5" fill="var(--line)"/>')
    return out


about = (f"Before and after. Today a logic analyzer shows a {value} on the wire that should be 80, and a person guesses which line of "
         f"code sent it. With Chameleon between the two, the wire is held with the {value} on it, and GDB goes back to the write: {name}, line {line}")
parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 536" role="img" font-family="Inter, Arial, sans-serif">',
         f"<title>{about}</title>",
         f"<style>svg{{{LIGHT}}}@media(prefers-color-scheme:dark){{svg{{{DARK}}}}}</style>",
         '<rect width="800" height="536" rx="10" fill="var(--paper)"/>',
         "<g>", *side(24, False), "</g>", "<g>", *side(424, True), "</g>", "</svg>", ""]
OUT.write_text("\n".join(parts), encoding="utf-8", newline="\n")
