"""Render a GDS to a PNG with KLayout and the PDK's layer colors.

Usage: python scripts/render_gds.py <in.gds> <out.png> [lyp] [width]
Runs with the KLayout Python module (the precheck venv has it). Fill and
the PR boundary layers are hidden so the cells, macro and routing show.
"""

import sys

import klayout.db as db
import klayout.lay as lay

gds, png = sys.argv[1], sys.argv[2]
lyp = sys.argv[3] if len(sys.argv) > 3 else None
width = int(sys.argv[4]) if len(sys.argv) > 4 else 1600

view = lay.LayoutView()
view.set_config('background-color', '#ffffff')
view.set_config('grid-visible', 'false')
view.set_config('text-visible', 'false')
view.load_layout(gds, True)
if lyp:
    view.load_layer_props(lyp)
view.max_hier()
for it in view.each_layer():
    name = (it.name or '').lower()
    if 'fill' in name or 'nofill' in name or 'filler' in name:
        it.visible = False
view.zoom_fit()
bbox = view.active_cellview().cell.dbbox()
height = round(width * bbox.height() / bbox.width())
view.save_image_with_options(png, width, height, 0, 0, 0, db.DBox(), False)
print(png, width, height)
