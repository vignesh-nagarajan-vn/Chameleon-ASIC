"""The frame of the website: which pages there are, what stands around them, and how a
Markdown file of the repository becomes a page. site.py puts the site together with it.

A page comes from playground/pages/NAME.html, from a Markdown file, or from both: then
the line <!-- markdown: docs/FILE.md --> in the HTML says where the document goes. Text
is never copied by hand, so a changed document changes the site with the next build."""
import html
import json
import posixpath
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = "https://vigneshnagarajan.me/Chameleon-ASIC/"
REPO = "https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC"


@dataclass(frozen=True)
class Page:
    path: str                # its address on the site
    name: str                # its name in the sidebar
    markdown: str = ""       # the document, from the root of the repository
    source: str = ""         # the HTML, in playground/pages


# The sidebar, from top to bottom. "Previous" and "Next" follow the same order.
GROUPS = [
    ("Start", [
        Page("index.html", "Overview", source="index.html"),
        Page("getting-started.html", "Getting Started", "docs/running.md"),
        Page("writeup.html", "Write-up", "docs/writeup.md"),
    ]),
    ("From Byte to Code", [
        Page("find-the-line.html", "Find the Line", source="find-the-line.html"),
        Page("who-computed-it.html", "Who Computed It?", "demos/author/README.md", "who-computed-it.html"),
        Page("real-bugs.html", "Real Bugs", "demos/real-bugs/README.md", "real-bugs.html"),
        Page("on-a-real-wire.html", "On a Real Wire", source="on-a-real-wire.html"),
        Page("how-it-works.html", "How It Works", "docs/explainers/22-from-the-wire-to-the-code.md"),
    ]),
    ("Try It", [
        Page("pause-a-bus.html", "Pause a Bus", source="pause-a-bus.html"),
        Page("invent-a-protocol.html", "Invent a Protocol", source="invent-a-protocol.html"),
        Page("translate.html", "Translate", source="translate.html"),
        Page("real-devices.html", "Real Devices", source="real-devices.html"),
        Page("write-a-program.html", "Write a Program", source="write-a-program.html"),
        Page("run-the-chip.html", "Run the Chip", source="run-the-chip.html"),
        Page("inside.html", "Look Inside", source="inside.html"),
        Page("board/", "Virtual Board"),
    ]),
    ("Design", [
        Page("architecture.html", "Architecture", "docs/architecture.md", "architecture.html"),
        Page("instruction-set.html", "Instruction Set", "docs/isa.md"),
        Page("host-interface.html", "Host Interface", "docs/host-interface.md"),
        Page("protocols.html", "Protocols", "docs/protocols.md"),
        Page("add-a-protocol.html", "Add a Protocol", "docs/adding-a-protocol.md"),
        Page("images/", "Figures"),
    ]),
    ("Evidence", [
        Page("37-protocols.html", "37 Protocols", "docs/prereg.md", "37-protocols.html"),
        Page("real-hardware.html", "Real Hardware", "docs/real-hardware.md"),
        Page("verification.html", "Verification", "docs/verification.md"),
        Page("evidence.html", "Claims and Evidence", "docs/evidence.md"),
        Page("limitations.html", "Limitations", "docs/limitations.md"),
        Page("questions.html", "Questions", "docs/questions.md"),
    ]),
]
PAGES = [page for _, pages in GROUPS for page in pages]
DOCUMENTS = {page.markdown: page.path for page in PAGES if page.markdown}

# The site was one long page until 2026-12-31. Its addresses are in the README, the
# write-up, the form and in messages, so each one still leads to its place.
OLD = {
    "stop": "pause-a-bus.html#stop", "line": "pause-a-bus.html#line", "key": "pause-a-bus.html#key",
    "try": "write-a-program.html#try", "invent": "invent-a-protocol.html#invent", "translate": "translate.html#translate",
    "minute": "find-the-line.html#minute", "code": "find-the-line.html#code", "cases": "real-bugs.html#cases",
    "exam": "37-protocols.html#exam", "names": "37-protocols.html#exam", "devices": "real-devices.html#devices",
    "boards": "real-hardware.html#boards", "inside": "architecture.html#inside", "chip": "run-the-chip.html#chip",
    "board": "board/",
}

# GitHub draws these from text, with a script from another server. The same as a figure:
DIAGRAMS = {
    "HOST[RP2350 host": ("docs/images/chameleon-block.svg", "The host talks to the chip over SPI. Four engines share one pipeline and one program memory, and a crossbar connects them and two lanes to 19 pins"),
    "Q[TX queue": ("docs/images/lane.svg", "One lane. Sending: queue, CRC, bit stuffer, line encoder. Receiving: bit sampler, line decoder, sync matcher, destuffer, CRC, buffer"),
}

LOGO = ('<svg viewBox="0 0 46 38" width="36" height="30" aria-hidden="true"><path fill="currentColor" d="M7 22C7 10 17 2 30 3c8 0 10 5 14 13 1 3-1 5-4 5H29l4 5h-9l-4-6h-5'
        'c-6 0-9 3-8 7 2 6 11 5 11 0 0-3-4-4-5-2 3 0 3 4 0 4-5 0-5-8 2-8 11 0 9 16-2 16C4 37 0 31 2 25c1-3 3-5 5-6"/>'
        '<circle cx="33" cy="12" r="5" fill="var(--paper)"/><circle cx="34" cy="12" r="2.6" fill="var(--hit)"/>'
        '<path d="M12 12l4 4m1-8 4 5m3-8 2 6" stroke="var(--paper)" stroke-width="2.5" stroke-linecap="round"/></svg>')


# This figure has two halves and takes its colors from the page, so it is part of the page:
# it follows the switch for light and dark, and the halves stand below each other on a phone.
DRAWN = {"docs/images/byte-to-code.svg", "docs/images/who-computed.svg"}


def halves(picture):
    text = (ROOT / picture).read_text(encoding="utf-8")
    width, height = map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', text).groups())
    left, right = re.findall(r"<g>\n(.*?)\n</g>", text, re.S)
    label = re.search(r"<title>(.*?)</title>", text)[1]
    return (f'<div class="halves" role="img" aria-label="{label}">' + "".join(
        f'<svg viewBox="{x} 0 {width // 2} {height}" aria-hidden="true">{half}</svg>' for x, half in ((0, left), (width // 2, right))) + "</div>")


# Title case

SMALL = {"a", "an", "the", "and", "but", "or", "nor", "of", "on", "in", "to", "at", "by", "as", "for", "vs"}
AS_WRITTEN = {"sigrok", "pymodbus", "ir-ctl", "mpremote", "iverilog", "cocotb"}      # names that begin small


def title_words(words):
    """Title case for a list of words. A word with a capital, a digit, a dot, a slash or
    an underscore in it is a name or an abbreviation, and stays as it is."""
    bare = [w.strip("\"'“”‘’()[]?!.,:;*…") for w in words]
    real = [k for k, w in enumerate(bare) if re.search(r"[A-Za-z]", w)]
    last = max((k for k, w in enumerate(bare) if re.search(r"\w", w)), default=0)
    out = list(words)
    for k in real:
        word = bare[k]
        first = k == real[0] or words[k - 1].endswith(":") or words[k - 1] in ("·", "–")
        if word.lower() in SMALL and not first and k != last:
            if word[1:] == word[1:].lower():
                out[k] = words[k].replace(word, word.lower(), 1)
        elif word not in AS_WRITTEN and not re.search(r"[A-Z0-9_/]|\w\.\w", word):
            at = words[k].index(word)
            out[k] = words[k][:at] + word[0].upper() + words[k][at + 1:]
    return out


def title_case(text):
    """The same for the inside of an HTML heading. Tags and what is in <code> or
    <span class="as-is"> stay as they are."""
    parts = re.split(r"(<code\b.*?</code>|<span class=\"as-is\".*?</span>|<[^>]+>)", text, flags=re.S)
    words, places = [], []
    for k, part in enumerate(parts):
        if part.startswith("<code") or part.startswith('<span class="as-is"'):
            words.append("X1"), places.append(None)              # a word that is not touched
        elif not part.startswith("<"):
            pieces = re.split(r"(\s+)", part)
            for n, piece in enumerate(pieces):
                if piece and not piece.isspace():
                    words.append(html.unescape(piece)), places.append((k, n))
            parts[k] = pieces
    for place, word, new in zip(places, words, title_words(words)):
        if place and word != new:
            k, n = place
            parts[k][n] = html.escape(new, quote=False)
    return "".join("".join(p) if isinstance(p, list) else p for p in parts)


HEADING = re.compile(r"<h([1-6])\b([^>]*)>(.*?)</h\1>", re.S)


def headings_in_title_case(page):
    return HEADING.sub(lambda m: f"<h{m[1]}{m[2]}>{title_case(m[3])}</h{m[1]}>" if m[1] != "1" else m[0], page)


def plain(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", text))).strip()


def slug(text):
    """The anchor that GitHub gives a heading."""
    return re.sub(r"[^\w\- ]", "", plain(text).lower()).replace(" ", "-")


# Links

class Builder:
    """Collects the pictures that the documents use, and the links to check at the end."""

    def __init__(self, stop):
        self.stop, self.pictures, self.links = stop, {}, []

    def picture(self, path):
        """The place on the site of a picture of the repository."""
        if not (ROOT / path).is_file():
            self.stop(f"no picture {path}")
        folder, name = posixpath.split(path)
        target = "images/" + (name if folder == "docs/images" else path.replace("/", "-"))
        self.pictures[target] = path
        return target

    def link(self, address, folder, page, own=False):
        """Where a link leads, seen from `page`. `folder` is the place of the file with the
        link. A document that is on the site is opened there, and any other at GitHub.
        `own`: a link in a page of playground/pages, which names pages of the site."""
        up = "../" * page.path.count("/")
        address = html.unescape(address)
        if own and not re.match(r"[a-z]+:|#", address):
            if not address.startswith("images/") or address == "images/":
                self.links.append((page.path, address))
            elif address[7:] not in {p.name for p in (ROOT / "docs/images").iterdir()}:
                self.stop(f"{page.path}: no picture {address}")
            return address
        for home in (HOME, HOME.rstrip("/")):
            if address.startswith(home):
                address = "site:" + address[len(home):]
                break
        inside = re.match(re.escape(REPO) + r"/(?:blob|tree)/main/([^#?]*)(#.*)?$", address)
        if inside:
            path, anchor = inside[1], inside[2] or ""
        elif address.startswith("site:"):
            rest = address[5:].lstrip("/")
            if rest.startswith("#"):
                rest = OLD.get(rest[1:]) or self.stop(f"{page.path}: the old address {rest} leads nowhere")
            self.links.append((page.path, rest))
            return up + rest or "./"
        elif re.match(r"[a-z]+:", address):
            return address
        elif address.startswith("#"):
            self.links.append((page.path, page.path + address))
            return address
        else:
            path, _, anchor = address.partition("#")
            path, anchor = posixpath.normpath(posixpath.join(folder, path)), anchor and "#" + anchor
            if path.startswith(".."):
                self.stop(f"{page.path}: {address} leads out of the repository")
        path = path.rstrip("/")
        for known in (path, path + "/README.md"):
            if known in DOCUMENTS:
                self.links.append((page.path, DOCUMENTS[known] + anchor))
                return up + DOCUMENTS[known] + anchor
        if path == "docs/images":
            return up + "images/"
        if not (ROOT / path).exists():
            self.stop(f"{page.path}: there is no {path}")
        return f"{REPO}/{'tree' if (ROOT / path).is_dir() else 'blob'}/main/{path}{anchor}"

    # Markdown

    def document(self, path, page):
        """A Markdown file as HTML, without its first heading."""
        from markdown_it import MarkdownIt
        text = (ROOT / path).read_text(encoding="utf-8")
        folder, up = posixpath.dirname(path), "../" * page.path.count("/")
        body = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"]).render(text)
        body = re.sub(r"<!--.*?-->", "", body, flags=re.S)

        def diagram(m):
            source = html.unescape(m[1])
            for sign, (picture, words) in DIAGRAMS.items():
                if sign in source:
                    return f'<p><img src="{up}{self.picture(picture)}" alt="{html.escape(words)}"></p>'
            return self.stop(f"{path}: this diagram has no figure in DIAGRAMS")
        body = re.sub(r'<pre><code class="language-mermaid">(.*?)</code></pre>', diagram, body, flags=re.S)
        # The badges are links that the site has already, drawn by another server
        body = re.sub(r'(?:<a [^>]*>)?<img src="https://(?:img\.shields\.io/|github\.com/)[^>]*>(?:</a>)?\s*', "", body)
        body = re.sub(r"<p>\s*</p>\n?", "", body)

        def drawn(m):
            picture = posixpath.normpath(posixpath.join(folder, html.unescape(m[1])))
            return halves(picture) if picture in DRAWN else m[0]
        body = re.sub(r'<p><img src="([^"]*)"[^>]*></p>', drawn, body)

        def image(m):
            address = m[1]
            if re.match(r"[a-z]+:", address):
                return self.stop(f"{path}: the picture {address} is on another server")
            picture = posixpath.normpath(posixpath.join(folder, html.unescape(address)))
            size = ""
            if picture.endswith(".svg"):
                box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', (ROOT / picture).read_text(encoding="utf-8"))
                size = f' width="{float(box[1]):.0f}" height="{float(box[2]):.0f}"' if box else ""
            return f'<img src="{up}{self.picture(picture)}"{size} loading="lazy"'
        body = re.sub(r'<img src="([^"]*)"', image, body)
        body = re.sub(r'(<a\b[^>]*?href=")([^"]*)"', lambda m: m[1] + html.escape(self.link(m[2], folder, page)) + '"', body)
        # A wide or a long table scrolls inside its own box
        def table(m):
            long = " long" if m[0].count("<tr>") > 40 else ""
            return f'<div class="table{long}" tabindex="0" role="region" aria-label="Table">{m[0]}</div>'
        body = re.sub(r"<table>.*?</table>", table, body, flags=re.S)
        body = body.replace("<pre>", '<pre tabindex="0">')
        seen = {}

        def heading(m):
            level, inner = int(m[1]), m[3]
            name = slug(inner)
            seen[name] = seen.get(name, -1) + 1
            anchor = name + (f"-{seen[name]}" if seen[name] else "")
            return f'<h{level} class="doc" id="{anchor}">{inner}</h{level}>'
        body = HEADING.sub(heading, body)
        return re.sub(r"^\s*<h1\b.*?</h1>\n?", "", body, count=1, flags=re.S)


# The parts of a page

def split(source):
    """What a page needs from an HTML file of its own: title, description, styles,
    scripts and the inside of <main>."""
    head, main = source.split("<main", 1)
    main = main.split(">", 1)[1].rsplit("</main>", 1)[0]
    title = re.search(r"<title>(.*?)</title>", head, re.S)[1]
    about = re.search(r'<meta name="description" content="([^"]*)"', head)[1]
    extra = re.findall(r'<link rel="stylesheet"[^>]*>|<script\b[^>]*></script>|<meta property="og:[^>]*>', head)
    return html.unescape(title), html.unescape(about), extra, main


def inline(text):
    """A heading of a Markdown file as HTML."""
    from markdown_it import MarkdownIt
    return re.sub(r"</?a\b[^>]*>", "", MarkdownIt("commonmark").renderInline(text))


def first(text):
    """The first paragraph of a document, short enough for a search engine."""
    blocks = [b for b in re.split(r"\n\s*\n", re.sub(r"<!--.*?-->", "", text, flags=re.S)) if re.match(r"[A-Za-z*]", b.strip()) and "img.shields.io" not in b]
    words = plain(inline(" ".join(blocks[0].split()))).split()
    out = ""
    for word in words:
        if len(out) + len(word) > 155:
            return out.rstrip(".,;:") + "…"
        out += (" " if out else "") + word
    return out


class Text(HTMLParser):
    """The text of a page, cut at its headings, for the search."""
    SKIP = {"script", "style", "svg", "noscript", "option"}

    def __init__(self):
        super().__init__()
        self.parts, self.heading, self.quiet = [["", "", []]], None, 0

    def handle_starttag(self, tag, attributes):
        if tag in self.SKIP:
            self.quiet += 1
        elif re.fullmatch(r"h[2-4]", tag) and dict(attributes).get("data-section"):
            self.parts.append([dict(attributes)["id"], "", []])
            self.heading = tag
        elif tag in ("p", "li", "td", "th", "div", "br", "dt", "dd", "pre", "tr"):
            self.parts[-1][2].append(" ")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.quiet -= 1
        elif tag == self.heading:
            self.heading = None

    def handle_data(self, data):
        if self.quiet:
            return
        if self.heading:
            self.parts[-1][1] += data
        else:
            self.parts[-1][2].append(data)


def finish(main, page):
    """Anchors for the headings that open a section, title case, and the list of them.
    A section heading is one of a document, or an h2 of class "big". The others name a
    part of a demo, such as "Call Stack"."""
    main = headings_in_title_case(main)
    used = set(re.findall(r'\bid="([^"]+)"', main))
    entries = []

    def mark(m):
        level, attributes, inner = m[1], m[2], m[3]
        kinds = (re.search(r'class="([^"]*)"', attributes) or ["", ""])[1].split()
        if level not in "234" or not {"big", "doc"} & set(kinds):
            return m[0]
        found = re.search(r'\bid="([^"]+)"', attributes)
        anchor = found[1] if found else slug(inner)
        if not found:
            if anchor in used:
                anchor += "-section"
            attributes += f' id="{anchor}"'
        entries.append((int(level), anchor, re.sub(r"<(?!/?code)[^>]+>", "", inner)))
        return f'<h{level}{attributes} data-section="1">{inner}<a class="anchor" href="#{html.escape(anchor)}" aria-label="Link to this section" tabindex="-1"></a></h{level}>'
    main = HEADING.sub(mark, main)
    ids = re.findall(r'\sid="([^"]+)"', main)
    twice = sorted({i for i in ids if ids.count(i) > 1})
    return main, entries, twice


def toc(entries, demo):
    """On This Page: the h2, and the h3 as long as the list stays short."""
    chosen = [e for e in entries if e[0] <= 3]
    if len(chosen) > 26:
        chosen = [e for e in entries if e[0] == 2]
    if len(chosen) < 3:
        return ""
    rows = "".join(f'<li{" class=sub" if level == 3 else ""}><a href="#{html.escape(anchor)}">{name}</a></li>'
                   for level, anchor, name in chosen)
    return ('<aside class="toc column"><details open><summary>On This Page</summary><nav aria-label="On This Page"><ol>'
            f'{rows}</ol></nav></details><script>if(innerWidth<{1500 if demo else 1240}){{const box=document.currentScript.previousElementSibling;box.open=false;box.parentNode.classList.remove("column")}}</script></aside>')


def sidebar(here, up):
    out = []
    for k, (group, pages) in enumerate(GROUPS):
        rows = "".join(f'<li><a href="{up + p.path if p.path != "index.html" else up or "./"}"{" aria-current=page" if p is here else ""}>{p.name}</a></li>' for p in pages)
        out.append(f'<p id="group-{k}">{group}</p><ul aria-labelledby="group-{k}">{rows}</ul>')
    return "".join(out)


def turn(here, up):
    k = PAGES.index(here)
    before, after = PAGES[k - 1] if k else None, PAGES[k + 1] if k + 1 < len(PAGES) else None
    link = lambda p, word: f'<a class="{word.lower()}" rel="{word[:4].lower()}" href="{up + p.path if p.path != "index.html" else up or "./"}"><span>{word}</span>{p.name}</a>' if p else "<span></span>"
    return f'<nav class="turn" aria-label="Previous and Next">{link(before, "Previous")}{link(after, "Next")}</nav>'


THEME = "(()=>{let t;try{t=localStorage.getItem('theme')}catch{}document.documentElement.dataset.theme=t||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');try{document.documentElement.dataset.side=localStorage.getItem('side')||'open'}catch{}})()"
# Only the front page needs it: an address of the old one-page site goes on to its new place.
FORWARD = """(()=>{const old=%s,go=()=>{const h=location.hash.slice(1),e=new URLSearchParams(location.search).get('example');
if(e)return location.replace('run-the-chip.html'+location.search+'#chip');
if(h.startsWith('try='))return location.replace('write-a-program.html#'+h);
if(Object.hasOwn(old,h))location.replace(old[h])};go();addEventListener('hashchange',go)})()"""


def wrap(page, title, about, extra, main, entries):
    """The whole HTML of a page."""
    up = "../" * page.path.count("/")
    front = page.path == "index.html"
    group = next(name for name, pages in GROUPS if page in pages)
    address = HOME + ("" if front else page.path)
    if not any("og:title" in e for e in extra):
        extra = [f'<meta property="og:type" content="website">', f'<meta property="og:url" content="{address}">',
                 f'<meta property="og:title" content="{html.escape(title)}">', f'<meta property="og:description" content="{html.escape(about)}">',
                 f'<meta property="og:image" content="{HOME}preview.png">', '<meta name="twitter:card" content="summary_large_image">', *extra]
    demo = bool(page.source and page.markdown)            # a wide demo above a document needs the place
    contents = toc(entries, demo)
    forward = f"<script>{FORWARD % json.dumps(OLD)}</script>\n" if front else ""
    sheets = [e for e in extra if e.startswith(("<link", "<style"))]
    scripts = [e for e in extra if e.startswith("<script")]
    metas = [e for e in extra if e.startswith("<meta")]
    line = "\n"
    return f"""<!doctype html>
<html lang="en" data-root="{up}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{forward}<script>{THEME}</script>
<title>{html.escape(title, quote=False)}</title>
<meta name="description" content="{html.escape(about)}">
{line.join(metas)}
<link rel="canonical" href="{address}">
<link rel="icon" href="{up}logo.svg" type="image/svg+xml">
<link rel="stylesheet" href="{up}style.css">
<link rel="stylesheet" href="{up}frame.css">
{line.join(sheets)}
<script type="module" src="{up}frame.js"></script>
{line.join(scripts)}
</head>
<body>
<a class="skip" href="#content">Skip to the content</a>
<div id="sidebar" class="side">
<div class="side-head"><a class="brand" href="{up or './'}">{LOGO}Chameleon</a><button type="button" id="close" aria-label="Close the menu"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
<button type="button" class="find" data-search><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="m16 16 5 5"/></svg><span>Search</span><kbd>Ctrl K</kbd></button></div>
<nav aria-label="All pages">{sidebar(page, up)}</nav>
</div>
<div id="shade" hidden></div>
<div class="body">
<div class="top">
<button type="button" id="menu" aria-controls="sidebar" aria-expanded="true" aria-label="Menu"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
<a class="brand" href="{up or './'}">{LOGO}Chameleon</a>
<span class="where">{group}<i>/</i>{page.name}</span>
<button type="button" class="find small" data-search aria-label="Search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="m16 16 5 5"/></svg></button>
<a class="github" href="{REPO}"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8"/></svg>GitHub</a>
<button type="button" id="theme" aria-label="Dark theme" aria-pressed="false"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path class="half" d="M12 4a8 8 0 0 1 0 16z"/></svg></button>
</div>
<div class="columns{(' with-toc demo' if demo else ' with-toc') if contents else ''}">
{contents}
<main id="content" tabindex="-1">
{main.strip()}
{turn(page, up)}
</main>
</div>
</div>
</body>
</html>
"""


def search_index(pages):
    """What the search knows: for each part of a page its address, the page, the heading and the text."""
    rows = []
    for page, main in pages:
        reader = Text()
        reader.feed(main)
        for anchor, name, text in reader.parts:
            text = re.sub(r"\s+", " ", "".join(text)).strip()
            if text or name:
                rows.append([page.path + ("#" + anchor if anchor else ""), page.name, re.sub(r"\s+", " ", name).strip(), text])
    return json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
