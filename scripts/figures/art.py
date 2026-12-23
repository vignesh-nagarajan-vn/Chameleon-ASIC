"""Shared framing and typography for the write-up."""
from html import escape
from pathlib import Path

OUT = Path("docs/images")
SRC = Path("scripts/figures")
INK = "#172d46"
BLUE = "#255aa1"
TEAL = "#007666"
AMBER = "#a04b11"


class Figure:
    def __init__(self, title, subtitle, height):
        self.parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                      f'viewBox="0 0 800 {height}" font-family="Arial, sans-serif" fill="{INK}">',
                      f'<title>{escape(title)}</title><rect width="800" height="{height}" fill="white"/>']
        self.label(24, 34, title, size=22, bold=True)
        self.label(24, 58, subtitle, color="#46596d")

    def label(self, x, y, text, color=INK, size=15, anchor="start", bold=False):
        weight = "bold" if bold else "normal"
        self.parts.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" '
                          f'font-size="{size}" font-weight="{weight}">{escape(str(text))}</text>')

    def box(self, x, y, width, height, color):
        self.parts.append(f'<rect x="{x:g}" y="{y:g}" width="{width:g}" height="{height:g}" fill="{color}"/>')

    def line(self, path, color=INK, width=2):
        self.parts.append(f'<path d="{path}" stroke="{color}" stroke-width="{width}" fill="none"/>')

    def save(self, name):
        (OUT / f"{name}.svg").write_text("\n".join(self.parts + ["</svg>", ""]), encoding="utf-8", newline="\n")
