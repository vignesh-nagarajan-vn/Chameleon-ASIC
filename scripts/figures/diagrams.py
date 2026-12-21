"""Frame WaveDrom output and annotate the KLayout raster."""
from base64 import b64encode
from pathlib import Path
import sys
import re

import wavedrom
from art import Figure, SRC, OUT, TEAL, BLUE


def timing(name, title, note):
    source = (SRC / f"{name}.json").read_text()
    svg = wavedrom.render(source).tostring().replace("text{font-size:", ".waves text{font-size:")
    w = int(re.search(r'width="(\d+)"', svg)[1])
    h = int(re.search(r'height="(\d+)"', svg)[1])
    fig = Figure(title, note, round(96 + h * 768 / w))
    fig.parts.append(f'<g class="waves" transform="translate(16,78) scale({768/w})">' +
                     svg[svg.index(">")+1:svg.rindex("</svg>")] + "</g>")
    fig.save(name)


timing("engine-pipeline", "Engine slots   /   E0 issues LD or ST at s",
       "E0 uses its own fetch at s+2 for data. It completes at s+4 and fetches the next instruction at s+6.")
timing("host-spi", "Host SPI   /   single-word transfers",
       "Each column spans eight SCK cycles, MSB first. READ inserts a turnaround byte after the address.")

image = Path(sys.argv[1]).read_bytes()
height = round(800 * int.from_bytes(image[20:24], "big") / int.from_bytes(image[16:20], "big"))
fig = Figure("Floorplan   /   program SRAM and standard cells",
             "KLayout   ·   final GDS   ·   PDK layer colors with fill hidden", height+122)
fig.parts.append(f'<image y="72" width="800" height="{height}" '
                 f'xlink:href="data:image/png;base64,{b64encode(image).decode()}"/>')
for x, y, label, size in [(46, 141, "Logic above SRAM", 184),
                          (435, 208, "Main logic rows", 162),
                          (48, 303, "Program SRAM", 161)]:
    fig.box(x, y, size, 32, "white")
    fig.label(x+12, y+21, label, BLUE, bold=True)
fig.line("M144 359V414H231", "white", 5)
fig.line("M144 359V414H231", TEAL, 2)
fig.label(240, 419, "Vertical power stripes extend across the SRAM.", TEAL, bold=True)
fig.save("floorplan")
