"""Assemble the GitHub Pages site: the demos of playground/pages, the documents of docs/
as pages, the write-up figures under images/, and around each page the same frame
(frame.py). The sealed list and its results are written into the page 37 Protocols.

Run after playground/build.sh: python3 playground/site.py [OUT [DIST]]
Needs markdown-it-py (playground/requirements.txt)."""
import hashlib
import html
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frame

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "images"
SOURCES = "https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/main/docs/images"
# Every figure has a place here, in the order of the page.
SECTIONS = [
    ("On the wire", "wire",
     "Recorded from the chip's pins in simulation. The labels are what the sigrok decoders read "
     "from them, except in the first six figures: there they are decoded from the edges or printed by GDB.",
     ["breakpoint", "serial", "usb", "wire-to-code", "byte-to-code", "who-computed", "trace-uart", "trace-spi", "trace-i2c", "trace-usb", "trace-can", "trace-replay"]),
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
STYLE = """<style>
.figures{display:grid;grid-template-columns:230px minmax(0,1fr);gap:40px;border-top:1px solid var(--line);padding:28px 0 46px;margin-top:20px}
.figures>div:first-child{position:sticky;top:80px;align-self:start}
.figures h2.big{font-size:22px;margin:0}
.figures p{font-size:15px;color:var(--muted)}
.figures figure{margin:0 0 26px;padding:16px;background:#fff;border:1px solid var(--line);border-radius:9px}
.figures img{display:block;width:100%;height:auto}
.wait img{clip-path:inset(0 100% 0 0)}
.trace img{transition:clip-path 1.6s linear}
@container page (max-width:820px){.figures{grid-template-columns:minmax(0,1fr);gap:22px}.figures>div:first-child{position:static}}
</style>
<script>
// Traces draw themselves from left to right when they come into view.
addEventListener('DOMContentLoaded', () => {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const seen = new IntersectionObserver(entries => entries.forEach(e => {
    if (!e.isIntersecting) return;
    e.target.classList.remove('wait');
    seen.unobserve(e.target);
  }), {threshold: .35});
  document.querySelectorAll('.trace').forEach(f => { f.classList.add('wait'); seen.observe(f); });
});
</script>"""


def title(path):
    """The figure's own title, or its name in docs/images/README.md."""
    found = re.search(r"<title>([^<]+)", path.read_text(encoding="utf-8"))
    if found:
        return re.sub(r"\s+", " ", html.unescape(found[1])).replace(" / ", ": ", 1)
    return "Block diagram of the chip"


def exam(page):
    """The page 37 Protocols with the sealed list in it, as docs/prereg.md scores it."""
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
            sys.exit(f"site.py: {mark} is not in 37-protocols.html once")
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


def figures():
    """The page of all figures, and the names of the files that it needs."""
    files = {p.name for p in IMAGES.iterdir() if p.suffix in (".svg", ".png")}
    placed = {name + ".svg" for *_, names in SECTIONS for name in names}
    if files - SKIP != placed:
        sys.exit(f"site.py: give these figures a place in SECTIONS: {sorted((files - SKIP) ^ placed)}")
    parts = []
    for heading, key, text, names in SECTIONS:
        rows = []
        for name in names:
            alt = html.escape(title(IMAGES / f"{name}.svg"))
            size = re.search(r'viewBox="0 0 (\d+) (\d+)"', (IMAGES / f"{name}.svg").read_text(encoding="utf-8"))
            rows.append(f'<figure{" class=trace" if key == "wire" else ""}><a href="{name}.svg">'
                        f'<img src="{name}.svg" alt="{alt}" width="{size[1]}" height="{size[2]}" loading="lazy"></a></figure>')
        parts.append(f'<section class="figures"><div><h2 class="big" id="{key}">{heading}</h2><p>{text}</p></div>'
                     f'<div>{"".join(rows)}</div></section>')
    main = (f'<h1>Figures</h1>\n<p>Every number and every edge comes from a recording, a report or the source. '
            f'<a href="{SOURCES}">How each figure is built</a></p>\n' + "\n".join(parts))
    return main, files


def content(page, build):
    """Title, description, what the head needs, and the inside of <main> of one page."""
    source = (ROOT / "playground" / "pages" / page.source).read_text(encoding="utf-8") if page.source else ""
    if page.source == "37-protocols.html":
        source = exam(source)
    if page.path == "images/":
        return "Figures · Chameleon", "The chip in figures: signals on the wire, the parts inside, the layout and the evidence.", [STYLE], figures()[0]
    folder = "playground/pages"
    if source:
        name, about, extra, main = frame.split(source)
    else:
        text = (ROOT / page.markdown).read_text(encoding="utf-8")
        heading = frame.title_case(frame.inline(re.search(r"^# (?:\d+\. )?(.+)$", text, re.M)[1]))
        main = f"<h1>{heading}</h1>\n<!-- markdown: {page.markdown} -->"
        name, about, extra = f"{frame.plain(heading)} · Chameleon", frame.first(text), []
    # The links of the page itself, before those of a document in it
    main = re.sub(r'(<a\b[^>]*?href=")([^"]*)"', lambda m: m[1] + html.escape(build.link(m[2], folder, page, own=True)) + '"', main)

    def put(m):
        return (f'<div class="prose">\n{build.document(m[1], page)}</div>\n<p class="note">This text is '
                f'<a href="{frame.REPO}/blob/main/{m[1]}"><code>{m[1]}</code></a> of the repository.</p>')
    main = re.sub(r"<!-- markdown: (\S+) -->", put, main)
    main = re.sub(r"<!-- figure: (\S+) -->", lambda m: frame.halves(m[1]), main)
    left = re.search(r"<!-- (?!size)[^>]*-->", main)
    if left:
        sys.exit(f"site.py: {page.path}: {left[0]} was not filled in")
    return name, about, extra, main


def main(out, dist=ROOT / "playground" / "dist"):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(dist, out)
    build = frame.Builder(lambda text: sys.exit(f"site.py: {text}"))
    pages, anchors = [], {}
    for page in frame.PAGES:
        if page.path == "board/":              # playground/build.sh leaves it out without a network
            raw = out / "board" / "index.html"
            if not raw.exists():
                print("site.py: the site has no virtual board", file=sys.stderr)
                continue
            name, about, extra, main = frame.split(raw.read_text(encoding="utf-8"))
            extra = [e for e in extra if "../style.css" not in e]
        else:
            name, about, extra, main = content(page, build)
        main, entries, twice = frame.finish(main, page)
        if twice:
            sys.exit(f"site.py: {page.path} has an id twice: {twice}")
        anchors[page.path] = set(re.findall(r'\sid="([^"]+)"', main))
        pages.append((page, main))
        target = out / (page.path + "index.html" if page.path.endswith("/") else page.path)
        target.parent.mkdir(exist_ok=True)
        target.write_text(frame.wrap(page, name, about, extra, main, entries), encoding="utf-8", newline="\n")
    known = {page.path for page in frame.PAGES}
    for here, address in [*build.links, *(("the old addresses", to) for to in frame.OLD.values())]:
        path, _, anchor = address.partition("#")
        path = path or "index.html"
        if path not in known and (out / path).is_file():
            continue
        if path not in known or path in anchors and anchor and anchor not in anchors[path]:
            if not (path == "board/" and anchor in ("selftest", "uart", "thermometer", "stopbus", "strip")):
                sys.exit(f"site.py: {here} has a link to {address}, which is not on the site")
    (out / "images").mkdir(exist_ok=True)
    for name in figures()[1]:
        shutil.copy2(IMAGES / name, out / "images" / name)
    for target, source in build.pictures.items():
        shutil.copy2(ROOT / source, out / target)
    (out / "search.json").write_text(frame.search_index(pages), encoding="utf-8", newline="\n")
    stamp(out)
    (out / ".nojekyll").write_text("")
    print(f"{out}: {len(pages)} pages")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / "playground" / "site", *map(Path, sys.argv[2:3]))
