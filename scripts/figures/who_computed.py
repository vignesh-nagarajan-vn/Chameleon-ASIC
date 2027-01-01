"""Who sent a byte, and who computed it: the wrong range of a motion sensor, as a picture.

    python scripts/figures/who_computed.py

Signal, lines and values are those of playground/web/who-bmi160.json, which playground/who.py
made from a recorded run. Its colors follow the system, as in byte_to_code.py.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUG = json.loads((ROOT / "playground/web/who-bmi160.json").read_text())
LIGHT = "--paper:#fff;--ink:#15181c;--muted:#59616b;--line:#d5dade;--faint:#f3f5f7;--hit:#c2410c;--wash:#fdeee3"
DARK = "--paper:#101317;--ink:#eceff2;--muted:#9aa3ad;--line:#343b43;--faint:#1a1f25;--hit:#ff8a4c;--wash:#3a2113"


def text(x, y, words, size=19, color="ink", anchor="start", bold=False, mono=False):
    more = ' font-weight="700"' if bold else ""
    more += ' font-family="JetBrains Mono, Menlo, Consolas, monospace"' if mono else ""
    return f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="var(--{color})"{more}>{words}</text>'


def box(x, y, width, height, hit=False):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="9" fill="var(--{"wash" if hit else "faint"})" stroke="var(--{"hit" if hit else "line"})"/>'


def card(x, y, step, what, hit=False):
    s = BUG["steps"][step]
    return [box(x, y, 352, 92, hit), text(x + 16, y + 30, what, 20, "hit" if hit else "ink", bold=True),
            text(x + 16, y + 55, s["function"], 16, "ink", mono=True),
            text(x + 16, y + 78, f'line {s["line"]}', 16, "muted", mono=True)]


def wire(x, y, width):
    """The wrong byte, from its first clock to where the chip holds it."""
    run = BUG["runs"]["bug"]
    last = [p for p in run["parts"] if p[2] == "data"][run["at"] - 1]
    edges, clock, out = run["edges"], 0, []
    points = []
    for k, (gap, level) in enumerate(edges[:last[1] + 2]):
        clock += min(gap, 900) if k else 0
        points.append((k, clock, level))
    points = [p for p in points if p[0] >= last[0] - 1]
    start, end = points[0][1], points[-1][1]
    for bit, top in ((1, y), (0, y + 38)):
        level = points[0][2] >> bit & 1
        path = f"M{x} {top + 24 * (1 - level)}"
        for _, clock, now in points[1:]:
            path += f"H{x + width * (clock - start) / (end - start):.1f}V{top + 24 * (1 - (now >> bit & 1))}"
        out.append(f'<path d="{path}H{x + width + 72}" fill="none" stroke="var(--ink)" stroke-width="2.2"/>')
    return out


ACROSS = '<path d="M376 138H412M402 128L414 138L402 148" fill="none" stroke="var(--hit)" stroke-width="5"/>'
sender = next(f for f in BUG["stack"] if f[0] == BUG["steps"][0]["function"])
assert sender[2] == BUG["steps"][0]["line"] and not any(f[0] == BUG["steps"][k]["function"] for f in BUG["stack"] for k in (1, 3))
wrong, right = (f"0x{BUG[k]:02X}" for k in ("wrong", "right"))
about = (f"A motion sensor gets {wrong} where {right} should be. The call stack shows line {BUG['steps'][0]['line']}, which sends the byte. "
         f"The way back leads on to line {BUG['steps'][3]['line']}, in a function that has returned, and to the table at line {BUG['steps'][1]['line']}, which the fix changed.")
parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 438" role="img" font-family="Inter, Arial, sans-serif">', f"<title>{about}</title>",
         f"<style>svg{{{LIGHT}}}@media(prefers-color-scheme:dark){{svg{{{DARK}}}}}</style>",
         '<rect width="800" height="438" rx="10" fill="var(--paper)"/>',
         # Two halves, which playground/frame.py puts below each other on a phone. The arrow is in both
         "<g>", text(24, 42, "Who sent it?", 26, bold=True), text(24, 68, "The call stack knows: these functions still run.", 16, "muted"),
         *card(24, 92, 0, f"Sends {wrong}"), ACROSS,
         '<path d="M200 224V196M190 206L200 194L210 206" fill="none" stroke="var(--hit)" stroke-width="5"/>',
         box(24, 224, 352, 190), text(40, 256, "The wire, held by the chip", 17, "muted"), *wire(84, 276, 196), text(40, 294, "SDA", 15, "muted"), text(40, 332, "SCL", 15, "muted"),
         text(40, 372, f"{wrong} should be {right}", 22, "hit", bold=True), text(40, 399, "the widest range, not 250 degrees per second", 15, "muted"), "</g>",
         "<g>", text(424, 42, "Who computed it?", 26, "hit", bold=True), text(424, 68, "They have returned. The way back finds them.", 16, "muted"),
         *card(424, 92, 3, "Picks the first entry"), ACROSS, *card(424, 224, 1, "The table begins with 2000", True),
         '<path d="M600 184V212M590 202L600 214L610 202" fill="none" stroke="var(--hit)" stroke-width="5"/>',
         text(440, 340, "The table should begin with 125.", 17, "muted"), text(440, 364, "That is what the fix changed.", 17, "muted"), "</g>", "</svg>", ""]
(ROOT / "docs/images/who-computed.svg").write_text("\n".join(parts), encoding="utf-8", newline="\n")
