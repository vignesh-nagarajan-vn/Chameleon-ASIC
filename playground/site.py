"""Assemble the GitHub Pages site: the playground at the root, with the sealed
list and its results written into it, and the write-up figures from docs/images
under images/, with an index page.

Run after playground/build.sh: python3 playground/site.py [OUT]"""
import hashlib
import html
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "images"
SOURCES = "https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/main/docs/images"
# Every figure has a place here, in the order of the page.
SECTIONS = [
    ("On the wire", "wire",
     "Recorded from the chip's pins in simulation. The labels are what the sigrok decoders read "
     "from them, except in the first four figures: there they are decoded from the edges or printed by GDB.",
     ["breakpoint", "serial", "usb", "wire-to-code", "trace-uart", "trace-spi", "trace-i2c", "trace-usb", "trace-can", "trace-replay"]),
    ("Inside the chip", "chip",
     "Four engines share one pipeline and one program memory. Two lanes do the work that happens "
     "on every bit. A crossbar puts any of them on any pin.",
     ["chameleon-block", "engine-pipeline", "engine", "lane", "pin", "host-spi"]),
    ("On silicon", "silicon",
     "The layout as it would be made: 8x4 tiles on a 130 nm process, 60 MHz. Read from the reports "
     "of the last run of the layout tools.",
     ["floorplan", "area", "timing"]),
    ("Why believe it", "proof",
     "Software that has never heard of the chip decides if it works. The hardware was frozen first, "
     "and most of its protocols were written afterwards.",
     ["judges", "sealed", "timeline", "verification", "buses", "mutation", "coverage", "programs", "lane-matrix"]),
]
PROGRAMS = "https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/main/programs/"
# The exclusion codes of docs/prereg/list.txt, after a number: "59 speak on top of ..."
RULES = {
    "X-STACK": "only read messages on top of another protocol",
    "X-NOPROTO": "measure something or are a line code alone",
    "X-DONE": "had a program already",
    "X-RATE": "are too fast for the chip",
    "X-PINS": "need more than 8 lines",
    "X-SAMEBITS": "have the same bits as a protocol that was done, or bundle many others",
    "X-UMBRELLA": "have the same bits as a protocol that was done, or bundle many others",
}
SKIP = {"playground.png", "chameleon-layout.png"}     # a page of this site; inside floorplan.svg
PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chameleon: figures</title>
<link rel="icon" href="../logo.svg" type="image/svg+xml">
<link rel="stylesheet" href="../style.css">
<style>
a.brand{{font-size:17px}}
.top{{padding:56px 0 40px}}
.top p{{max-width:700px;font-size:19px;margin-top:18px}}
.top a,.part a{{color:inherit}}.top a:hover,.part a:hover{{color:var(--hit)}}
.part{{display:grid;grid-template-columns:250px minmax(0,1fr);gap:48px;border-top:1px solid var(--ink);padding:28px 0 56px;scroll-margin-top:8px}}
.part>div:first-child{{position:sticky;top:24px;align-self:start}}
.part h2{{font-size:26px;letter-spacing:-.5px}}
.part p{{font-size:15px}}
figure{{margin:0;padding:0 0 30px}}
figure+figure{{border-top:1px solid var(--line);padding-top:30px}}
figure img{{display:block;width:100%;height:auto}}
.wait img{{clip-path:inset(0 100% 0 0)}}
.trace img{{transition:clip-path 1.6s linear}}
@media(max-width:930px){{.part{{grid-template-columns:1fr;gap:24px}}.part>div:first-child{{position:static}}}}
@media(max-width:760px){{.top{{padding:32px 0 24px}}.top p{{font-size:17px}}}}
</style>
</head>
<body>
{header}
<main class="wrap">
<section class="top">
<h1>The chip in figures</h1>
<p>Every number and every edge comes from a recording, a report or the source. <a href="{sources}">How each figure is built</a></p>
</section>
{parts}
</main>
<script>
// Traces draw themselves from left to right when they come into view.
if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {{
  const seen = new IntersectionObserver(entries => entries.forEach(e => {{
    if (!e.isIntersecting) return;
    e.target.classList.remove('wait');
    seen.unobserve(e.target);
  }}), {{threshold: .35}});
  document.querySelectorAll('.trace').forEach(f => {{ f.classList.add('wait'); seen.observe(f); }});
}}
</script>
</body>
</html>
"""


def title(path):
    """The figure's own title, or its name in docs/images/README.md."""
    found = re.search(r"<title>([^<]+)", path.read_text(encoding="utf-8"))
    if found:
        return re.sub(r"\s+", " ", html.unescape(found[1])).replace(" / ", ": ", 1)
    return "Block diagram of the chip"


def header(here="images"):
    """The bar of the front page, with its links as seen from images/ or board/."""
    page = (ROOT / "playground" / "web" / "index.html").read_text(encoding="utf-8")
    bar = re.search(r"<header>.*?</header>", page, re.S)[0]
    bar = re.sub(r'href="#', 'href="../#', bar).replace('href="images/"', 'href="./"' if here == "images" else 'href="../images/"')
    bar = bar.replace('href="board/"', 'href="../board/"' if here == "images" else 'href="./"')
    return re.sub(r'<div class="brand">(.*?)</div>', r'<a class="brand" href="../">\1</a>', bar, count=1, flags=re.S)


def exam(page):
    """The front page with the sealed list in it, as docs/prereg.md scores it."""
    sealed = (ROOT / "docs" / "prereg" / "list.txt").read_bytes()
    text = sealed.decode("utf-8")
    prereg = (ROOT / "docs" / "prereg.md").read_text(encoding="utf-8")
    digest = hashlib.sha256(sealed).hexdigest()
    if f"SHA-256 {digest}" not in prereg:
        sys.exit("site.py: docs/prereg/list.txt does not have the published hash")
    classes = dict(re.findall(r"^(\w+): (I|X-\w+)$", text.split("Classification of every")[1], re.M))
    order = {m[2]: (int(m[1]), m[3]) for m in re.finditer(r"^(\d+) \| (\w+) \| ([^|]+) \|", text, re.M)}
    passed = set(re.findall(r"^\| \d+ \| .*?\]\(\.\./programs/(\w+)\).*\*\*passed\*\* \|$", prereg, re.M))
    if {name for name, c in classes.items() if c == "I"} != set(order):
        sys.exit("site.py: the list and the classes disagree")
    if passed != set(order):                # the page tells the story of a full pass
        sys.exit(f"site.py: not passed in docs/prereg.md: {sorted(set(order) - passed)}")
    names = []
    for name, code in sorted(classes.items()):
        if code == "I":
            n, protocol = order[name]
            names.append(f'<li data-n="{n}"><a href="{PROGRAMS}{name}" title="{html.escape(protocol)}">{name}</a></li>')
        else:
            names.append(f'<li data-rule="{RULES[code]}">{name}</li>')
    for mark, new in {
        '<ul id="names"': f'<ul id="names" data-hash="{digest}"',
        "<!-- exam: names -->": "".join(names),
        "<!-- exam: state -->": f"{len(passed)} of {len(order)} passed",
        "<!-- exam: line -->": f"{len(classes)} decoders, {len(order)} protocols after the rules, {len(passed)} programs. "
                               "Not one gate was changed for them. Choose a name to run its program here.",
    }.items():
        if page.count(mark) != 1:
            sys.exit(f"site.py: {mark} is not in index.html once")
        page = page.replace(mark, new)
    return page


def stamp(out):
    """Name the version in every link between the site's own files. A browser
    keeps each file for ten minutes, and after an update it would otherwise
    show the new page with the old styles."""
    files = sorted(p for p in out.iterdir() if p.suffix in (".css", ".js", ".mjs", ".json"))
    version = hashlib.sha256(b"".join(p.name.encode() + p.read_bytes() for p in files)).hexdigest()[:10]
    names = "|".join(re.escape(p.name) for p in files)
    link = re.compile(rf"""(["'])((?:\.\.?/)?(?:{names}))\1""")
    for path in [*out.glob("*.html"), *out.glob("images/*.html"), *out.glob("board/*.html"), *out.glob("*.js"), *out.glob("*.mjs")]:
        old = path.read_text(encoding="utf-8")
        new = link.sub(rf"\1\2?v={version}\1", old)
        if new != old:
            path.write_text(new, encoding="utf-8", newline="\n")


def main(out):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "playground" / "dist", out)
    front = out / "index.html"
    front.write_text(exam(front.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    (out / "images").mkdir()
    files = {p.name for p in IMAGES.iterdir() if p.suffix in (".svg", ".png")}
    placed = {name + ".svg" for *_, names in SECTIONS for name in names}
    if files - SKIP != placed:
        sys.exit(f"site.py: give these figures a place in SECTIONS: {sorted((files - SKIP) ^ placed)}")
    for name in files:
        shutil.copy2(IMAGES / name, out / "images" / name)
    parts = []
    for heading, key, text, names in SECTIONS:
        figures = []
        for name in names:
            alt = html.escape(title(IMAGES / f"{name}.svg"))
            size = re.search(r'viewBox="0 0 (\d+) (\d+)"', (IMAGES / f"{name}.svg").read_text(encoding="utf-8"))
            figures.append(f'<figure{" class=trace" if key == "wire" else ""}><a href="{name}.svg">'
                           f'<img src="{name}.svg" alt="{alt}" width="{size[1]}" height="{size[2]}"></a></figure>')
        parts.append(f'<section class="part" id="{key}"><div><h2>{heading}</h2><p>{text}</p></div>'
                     f'<div>{"".join(figures)}</div></section>')
    (out / "images" / "index.html").write_text(
        PAGE.format(header=header(), sources=SOURCES, parts="\n".join(parts)), encoding="utf-8")
    board = out / "board" / "index.html"
    if board.exists():                     # playground/build.sh leaves it out without a network
        page = board.read_text(encoding="utf-8")
        if page.count("<!-- header -->") != 1:
            sys.exit("site.py: board/index.html has no place for the header")
        board.write_text(page.replace("<!-- header -->", header("board")), encoding="utf-8", newline="\n")
    stamp(out)
    (out / ".nojekyll").write_text("")
    print(f"{out}: playground and {len(placed)} figures")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / "playground" / "site")
