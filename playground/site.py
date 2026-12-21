"""Assemble the GitHub Pages site: the playground at the root and the
write-up figures from docs/images under images/, with an index page.

Run after playground/build.sh: python3 playground/site.py [OUT]"""
import html
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "images"
PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chameleon · Figures</title>
<link rel="icon" href="../logo.svg" type="image/svg+xml">
<style>
body{{margin:0 auto;max-width:1100px;padding:24px;font:15px/1.5 system-ui,sans-serif;color:#1a2035;background:#f5f6fa}}
a{{color:#5445db}}
figure{{margin:0 0 28px;background:white;border:1px solid #dde1eb;border-radius:12px;padding:16px}}
img{{max-width:100%;height:auto;display:block;margin:auto}}
figcaption{{margin-top:10px;font-size:14px;color:#606b82}}
</style>
</head>
<body>
<p><a href="../">Playground</a> · <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/main/docs/images">Sources and how each figure is built</a></p>
<h1>Chameleon figures</h1>
{figures}
</body>
</html>
"""


def titles():
    """Figure names from the tables in docs/images/README.md: [Title](file)."""
    found = {}
    for title, name in re.findall(r"\[([^\]]+)\]\(([\w.-]+\.(?:svg|png))\)",
                                  (IMAGES / "README.md").read_text()):
        found.setdefault(name, title)
    return found


def main(out):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "playground" / "dist", out)
    (out / "images").mkdir()
    names = titles()
    files = sorted(p for p in IMAGES.iterdir() if p.suffix in (".svg", ".png"))
    files.sort(key=lambda p: (p.name not in names, list(names).index(p.name)
                              if p.name in names else 0, p.name))
    figures = []
    for path in files:
        shutil.copy2(path, out / "images" / path.name)
        caption = html.escape(names.get(path.name, path.stem))
        figures.append(f'<figure><a href="{path.name}"><img src="{path.name}" alt="{caption}" '
                       f'loading="lazy"></a><figcaption>{caption} · {path.name}</figcaption></figure>')
    (out / "images" / "index.html").write_text(PAGE.format(figures="\n".join(figures)))
    (out / ".nojekyll").write_text("")
    print(f"{out}: playground and {len(files)} figures")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / "playground" / "site")
