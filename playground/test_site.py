"""The finished website against the rules that it was built by.

    python3 playground/test_site.py [SITE]        SITE as playground/site.py wrote it

It reads the built files and not the builder: every link leads somewhere, every subheading
is in title case, every page has the same frame, the search knows every page, nothing comes
from another server, and no demo or note of the old one-page site is lost. Each check runs
on planted faults too. test_site.cjs does the rest in a browser."""
import html
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
SITE = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "playground" / "site")

# The map of the site, written down again. The builder has its own list.
MENU = {
    "Start": {"./": "Overview", "getting-started.html": "Getting Started", "writeup.html": "Write-up"},
    "From Byte to Code": {"find-the-line.html": "Find the Line", "who-computed-it.html": "Who Computed It?", "real-bugs.html": "Real Bugs", "on-a-real-wire.html": "On a Real Wire", "how-it-works.html": "How It Works"},
    "Try It": {"pause-a-bus.html": "Pause a Bus", "invent-a-protocol.html": "Invent a Protocol", "translate.html": "Translate", "real-devices.html": "Real Devices",
               "write-a-program.html": "Write a Program", "run-the-chip.html": "Run the Chip", "inside.html": "Look Inside", "board/": "Virtual Board"},
    "Design": {"architecture.html": "Architecture", "instruction-set.html": "Instruction Set", "host-interface.html": "Host Interface", "protocols.html": "Protocols",
               "add-a-protocol.html": "Add a Protocol", "images/": "Figures"},
    "Evidence": {"37-protocols.html": "37 Protocols", "real-hardware.html": "Real Hardware", "verification.html": "Verification", "evidence.html": "Claims and Evidence",
                 "limitations.html": "Limitations", "questions.html": "Questions"},
}
ORDER = [(address, name) for pages in MENU.values() for address, name in pages.items()]
# Documents that are pages. Each one is named here with a page, so that a copy by hand is noticed.
DOCUMENTS = {"docs/running.md": "getting-started.html", "docs/writeup.md": "writeup.html", "demos/real-bugs/README.md": "real-bugs.html", "demos/author/README.md": "who-computed-it.html",
             "docs/explainers/22-from-the-wire-to-the-code.md": "how-it-works.html", "docs/architecture.md": "architecture.html", "docs/isa.md": "instruction-set.html",
             "docs/host-interface.md": "host-interface.html", "docs/protocols.md": "protocols.html", "docs/adding-a-protocol.md": "add-a-protocol.html",
             "docs/prereg.md": "37-protocols.html", "docs/verification.md": "verification.html", "docs/evidence.md": "evidence.html",
             "docs/real-hardware.md": "real-hardware.html", "docs/limitations.md": "limitations.html", "docs/questions.md": "questions.html"}
# What a demo says about itself: what is recorded, what is simulated, what is mine. None may get lost.
NOTES = {
    "index.html": ["recorded from a simulation of its netlist and slowed down", "No chip has been made yet"],
    "find-the-line.html": ["in simulation, and from GDB. The pauses between the bytes are cut", "The I2C driver is Zephyr's, unchanged", "the model of the memory chip are mine",
                           "Drawn from the recorded pins of the chip's RTL, in simulation"],
    "real-bugs.html": ["one commit before the fix, unchanged", "The bug was known, and so was the wrong byte", "the model of the device are mine", "Apache License 2.0"],
    "who-computed-it.html": ["one commit before the fix, unchanged", "The bug was known, and so was the wrong byte", "the model of the device are mine", "Apache License 2.0", "It does not know which of them is wrong"],
    "pause-a-bus.html": ["drawn from the pins of the chip's RTL in simulation", "between models of a controller and a sensor", "Each stop is cut short on the page",
                         "between models of two UARTs at 460,800 baud", "with Linux and the keyboard in QEMU and a standard GDB"],
    "architecture.html": ["Rates from simulation"],
    "37-protocols.html": ["both in simulation, with a sigrok decoder as the judge and a damaged signal that it must reject", "A decoder can be more tolerant than a standard",
                          "23 slow protocols were tested faster than in life", "with the input pins recorded from its RTL test"],
    "real-devices.html": ["because it is not made yet", "a simulation, and real signals from the", "six programs failed that had passed all of my tests"],
    "real-hardware.html": ["That part makes the signals on the cable", "No sensor was connected", "An FPGA is not the finished chip"],
    "on-a-real-wire.html": ["The session is shortened", "An FPGA is not the finished chip"],
    "invent-a-protocol.html": ["The Hardcaml chip in this page, a simulation. A slow line plays faster here than in life"],
    "translate.html": ["The bits come across, not what they mean"],
    "write-a-program.html": ["A simulation of the hardware description at 60 MHz, clock by clock", "A run lasts at most 5 ms", "stays in your browser, or in the link if you share it"],
    "run-the-chip.html": ["The Hardcaml source of the chip, compiled to JavaScript", "SRAM as a behavioral model", "Nothing leaves your browser"],
    "board/index.html": ["The chip has not been made, and this is not its board"],
}
# The ids of the old page, which tests, the film and links use, and where each one is now.
IDS = {
    "index.html": "livedie ld-pause ld-say ld-die ld-places ld-wave",
    "find-the-line.html": "codepicture code when ask says theline bus cfile listing-c gdbdid stack variables recorded minute",
    "real-bugs.html": "cases code when ask says theline bus cfile listing-c gdbdid stack variables recorded",
    "who-computed-it.html": "cases code when ask says theline bus cfile listing-c steps calls",
    "pause-a-bus.html": "stop stage state replay mine wires gdbtitle gdb edit value address step sidetitle command answer unit line type typed linestate linewires linelog change changed got typedline key",
    "architecture.html": "inside", "37-protocols.html": "exam examstate examplay examline names",
    "real-devices.html": "devices devicelist devicestate devicewires devicesaid devicefacts", "real-hardware.html": "boards",
    "invent-a-protocol.html": "invent inventform inventwords inventany inventstate inventwire inventsheet inventresult",
    "translate.html": "translate transform transfrom transto transany transstate transin transsaid transout transresult", "write-a-program.html": "try editor",
    "run-the-chip.html": "chip title blurb status tabs settings fields bytes random hint baud pin values hexhint hexbaud reg reghint count text texthint modes uart spi save signal scale plot trace logic cursor window loading progress decodedtitle decoded format file engines toggle listing",
}
failed = []


def check(what, good, detail=""):
    if not good:
        failed.append(what)
        print(f"FAILED {what}{': ' + str(detail)[:700] if detail else ''}")


# Title case, by a second set of rules: word for word, and not with the function of the builder
LITTLE = set("a an the and but or nor of on in to at by as for vs".split())
NAMES = {"sigrok", "pymodbus", "ir-ctl", "mpremote", "iverilog", "cocotb"}


def not_title(heading):
    """The words of a heading that break the rule. `heading` is HTML."""
    text = re.sub(r"<code\b.*?</code>|<span class=\"as-is\">.*?</span>\)?", " \u0001 ", heading, flags=re.S)
    words = html.unescape(re.sub(r"<[^>]+>", "", text)).split()
    words = [w for w in words if re.search(r"[\w\u0001]", w)]
    bad = []
    for k, word in enumerate(words):
        core = re.sub(r"^\W+|\W+$", "", word)
        if not core or core == "\u0001" or core[0].isdigit() or core in NAMES or "_" in core or re.search(r"\w\.\w", core) or "/" in core:
            continue
        lead = all(not re.search(r"[A-Za-z\u0001]", w) for w in words[:k]) or words[k - 1].endswith(":")
        edge = lead or k == len(words) - 1
        if core.lower() in LITTLE and not edge:
            if core != core.lower():
                bad.append(core)
        elif core[0].islower() and core == core.lower():
            bad.append(core)
    return bad


assert not_title("What is inside") == ["is", "inside"] and not_title("What Is Inside") == []
assert not_title("Rules And Results") == ["And"] and not_title("On the wire") == ["wire"] and not_title("The Word To Look Up To") == ["To"]
assert not_title("Runs of <code>uart_tx</code> and thermostat.c") == [] and not_title("37 protocols") == ["protocols"] and not_title("GDB, unmodified") == ["unmodified"]

spec = importlib.util.spec_from_file_location("playground_site", ROOT / "playground" / "site.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
frame = builder.frame
for before, after in {
    "What is inside": "What Is Inside", "The day a chip arrives": "The Day a Chip Arrives", "37 protocols I did not pick": "37 Protocols I Did Not Pick",
    "Which line wrote the 21?": "Which Line Wrote the 21?", "In a minute, with only Python": "In a Minute, With Only Python".replace("With", "With"),
    "Runs of <code>uart_tx</code> on I2C": "Runs of <code>uart_tx</code> on I2C", "How sigrok reads it": "How sigrok Reads It", "thermostat.c": "thermostat.c",
    "4. the seal": "4. The Seal", "A word to look up to": "A Word to Look Up To", "Why: the reason": "Why: The Reason", "“not yet” and why": "“Not Yet” and Why",
    "Questions &amp; answers": "Questions &amp; Answers", 'Call stack <span class="as-is">(gdb) <span id="gdbdid">backtrace</span></span>': 'Call Stack <span class="as-is">(gdb) <span id="gdbdid">backtrace</span></span>',
}.items():
    check(f"title case of {before!r}", frame.title_case(before) == after, frame.title_case(before))

files = sorted(SITE.rglob("*.html"))
text = {str(f.relative_to(SITE)): f.read_text(encoding="utf-8") for f in files}
boardless = "board/index.html" not in text                # a build without a network
wanted = {(a + "index.html" if a.endswith("/") else a).removeprefix("./") for a, _ in ORDER} - ({"board/index.html"} if boardless else set())
check("the pages", set(text) == wanted, set(text) ^ wanted)
main = {name: re.search(r"<main\b.*</main>", page, re.S)[0] for name, page in text.items()}
ids = {name: re.findall(r'\sid="([^"]+)"', page) for name, page in text.items()}


def links(pages):
    """Every address in the pages that leads nowhere."""
    bad = []
    for name, page in pages.items():
        folder = (SITE / name).parent
        for tag, address in re.findall(r'<(\w+)\b[^>]*?\s(?:href|src|poster)="([^"]*)"', page):
            address = html.unescape(address)
            if re.match(r"(https?|mailto):", address):
                if tag in ("link", "script", "img", "source", "video", "iframe") and not re.search(rf'<link rel="canonical" href="{re.escape(address)}"', page):
                    bad.append(f"{name}: {tag} from another server, {address}")
                if address.startswith("https://vigneshnagarajan.me") and tag == "a":
                    bad.append(f"{name}: {address} leaves the site to come back")
                continue
            path, _, anchor = address.partition("#")
            path = path.partition("?")[0]
            target = (folder / unquote(path)).resolve() if path else SITE / name
            if target.is_dir():
                target = target / "index.html"
            if boardless and "/board/" in str(target):
                continue
            if not target.is_file():
                bad.append(f"{name}: no file {address}")
            elif anchor and target.suffix == ".html":
                there = ids.get(str(target.relative_to(SITE.resolve())) if path else name, [])
                if unquote(anchor) not in there and not (target.parent.name == "board" and anchor in ("selftest", "uart", "thermometer", "stopbus", "strip")):
                    bad.append(f"{name}: no place {address}")
    return bad


found = links(text)
check("every link leads somewhere, and nothing comes from another server", not found, found)
for fault in ('<a href="nowhere.html">x</a>', '<a href="limitations.html#nothing">x</a>', '<img src="https://example.com/x.png">', '<script src="https://example.com/x.js"></script>'):
    check(f"planted: {fault}", len(links({"index.html": fault})) == 1)
for sheet in [*SITE.glob("*.css"), *SITE.glob("board/*.css")]:
    css = sheet.read_text(encoding="utf-8")
    check(f"{sheet.name}: nothing from another server", not re.search(r"@import|url\((?!['\"]?data:)", css))
    check(f"{sheet.name}: title case is in the text and not in the style", "capitalize" not in css)
for script in [*SITE.glob("*.js"), *SITE.glob("*.mjs")]:
    check(f"{script.name}: loads nothing from another server", not re.search(r"""(?:fetch|import|Worker)\s*\(\s*['"`]https?:|from ['"]https?:""", script.read_text(encoding="utf-8")))

count = 0
for name, page in text.items():
    here = {"index.html": "./"}.get(name, name.replace("index.html", ""))
    up = "../" if "/" in name else ""
    # Subheadings: in the page, in the sidebar, in "On This Page"
    headings = [m[1] for m in re.finditer(r"<h[23]\b[^>]*>(.*?)</h[23]>", main[name], re.S)]
    side = re.search(r'<nav aria-label="All pages">(.*?)</nav>', page, re.S)[1]
    contents = re.search(r'<nav aria-label="On This Page">(.*?)</nav>', page, re.S)
    listed = re.findall(r"<a [^>]*>(.*?)</a>", contents[1]) if contents else []
    for heading in [*headings, *re.findall(r"<(?:p|a)\b[^>]*>(.*?)</(?:p|a)>", side), *listed]:
        count += 1
        check(f"{name}: title case of {heading!r}", not not_title(heading), not_title(heading))
    # The frame
    groups = [html.unescape(g) for g in re.findall(r"<p id=\"group-\d\">(.*?)</p>", side)]
    rows = [(a.removeprefix("../"), label) for a, label in re.findall(r'<a href="([^"]*)"[^>]*>(.*?)</a>', side)]
    check(f"{name}: the sidebar", groups == list(MENU) and [(a or "./", n) for a, n in rows] == ORDER, rows)
    current = re.findall(r'<a href="([^"]*)" aria-current=page>', side)
    check(f"{name}: one page is marked, this one", len(current) == 1 and (current[0].removeprefix(up) or "./") == here, current)
    at = [a for a, _ in ORDER].index(here)
    turn = re.search(r'<nav class="turn".*?</nav>', page, re.S)[0]
    for word, k in (("previous", at - 1), ("next", at + 1)):
        got = re.search(rf'<a class="{word}"[^>]*href="([^"]*)"><span>\w+</span>(.*?)</a>', turn)
        want = ORDER[k] if 0 <= k < len(ORDER) else None
        check(f"{name}: {word}", (got and ((got[1].removeprefix(up) or "./"), got[2])) == want, turn)
    sections = re.findall(r'<h[234]\b[^>]*\bid="([^"]+)"[^>]*data-section="1"', main[name])
    top = re.findall(r'<h[23]\b[^>]*data-section="1"', main[name])
    check(f"{name}: On This Page is there from three subheadings on", bool(contents) == (len(top) >= 3), len(top))
    check(f"{name}: On This Page leads to headings of this page", all(unquote(html.unescape(a)) in sections for a in re.findall(r'href="#([^"]*)"', contents[1] if contents else "")))
    check(f"{name}: one h1", len(re.findall(r"<h1\b", page)) == 1)
    check(f"{name}: no id twice", len(ids[name]) == len(set(ids[name])), {i for i in ids[name] if ids[name].count(i) > 1})
    check(f"{name}: a title and a description", re.search(r"<title>[^<]{8,}</title>", page) and re.search(r'<meta name="description" content="[^"]{40,}"', page))
    check(f"{name}: every picture says what it shows", all(re.search(r'\salt="[^"]{8,}"', i) for i in re.findall(r"<img\b[^>]*>", main[name])))
    check(f"{name}: no Markdown is left", not re.search(r"```|\]\((?:\.|http)|<!-- ", re.sub(r"<(pre|code)\b.*?</\1>", "", main[name], flags=re.S)))

flat = {name: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m))) for name, m in main.items()}
for name, notes in NOTES.items():
    for note in notes if name in flat else []:
        check(f"{name}: the note {note!r}", note in flat[name])
for name, wanted in IDS.items():
    check(f"{name}: the ids of the demo", set(wanted.split()) <= set(ids[name]), set(wanted.split()) - set(ids[name]))

# One source: what a document says is on its page, headings and paragraphs, in its order
for source, name in DOCUMENTS.items():
    raw = (ROOT / source).read_text(encoding="utf-8")
    raw = re.sub(r"<!--.*?-->|^```.*?^```", "", raw, flags=re.S | re.M)
    squeeze = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    page = squeeze(flat[name])
    parts = [p for p in re.split(r"\n\s*\n", raw) if re.match(r"[A-Za-z#*\d]", p) and not re.match(r"# ", p)]
    plain = [squeeze(re.sub(r"!?\[((?:[^\[\]]|\[[^\]]*\])*)\]\([^)]*\)", lambda m: "" if m[0].startswith("!") else m[1], re.sub(r"^\d+\. |<[^>]+>", "", p, flags=re.M))) for p in parts]
    lost = [p[:80] for p in plain if p and p not in page]
    # A numbered list and an entity can differ in the plain text, a whole paragraph cannot
    check(f"{source} is on {name}", len(lost) <= len(plain) * .06, lost)

index = json.loads((SITE / "search.json").read_text(encoding="utf-8"))
for a, label in ORDER:
    page = a.removeprefix("./") or "index.html"
    if boardless and page == "board/":
        continue
    rows = [r for r in index if r[0].partition("#")[0] == page]
    body = flat[page + "index.html" if page.endswith("/") else page]
    check(f"the search knows {page}", rows and {r[1] for r in rows} == {label} and sum(len(r[3]) + len(r[2]) for r in rows) > .75 * len(body), sum(len(r[3]) for r in rows))
    for r in rows:
        anchor = r[0].partition("#")[2]
        check(f"the search leads to {r[0]}", not anchor or anchor in ids[page + "index.html" if page.endswith("/") else page])

# The site is only built while every protocol of the sealed list has passed, and the list has its hash
page37 = (ROOT / "playground/pages/37-protocols.html").read_text(encoding="utf-8")
for what, old, new in (("one protocol did not pass", "**passed** |", "**failed** |"), ("another hash", "SHA-256 ", "SHA-256 0")):
    with tempfile.TemporaryDirectory() as folder:
        docs = Path(folder, "docs", "prereg")
        docs.mkdir(parents=True)
        (docs / "list.txt").write_bytes((ROOT / "docs/prereg/list.txt").read_bytes())
        prereg = (ROOT / "docs/prereg.md").read_text(encoding="utf-8")
        assert old in prereg
        (docs.parent / "prereg.md").write_text(prereg.replace(old, new, 1) if "pass" in what else prereg.replace(old, new), encoding="utf-8")
        builder.ROOT = Path(folder)
        try:
            builder.exam(page37)
            check(f"the builder stops: {what}", False)
        except SystemExit:
            pass
        builder.ROOT = ROOT
check("the results of the sealed list are on the page", "37 of 37 passed" in flat["37-protocols.html"] and len(re.findall(r'<li data-n="\d+"><a ', main["37-protocols.html"])) == 37)

if failed:
    sys.exit(f"{len(failed)} checks failed")
print(f"{len(text)} pages: every link leads somewhere, {count} subheadings are in title case, {sum(map(len, NOTES.values()))} notes and {sum(len(v.split()) for v in IDS.values())} ids of the demos are there, "
      f"{len(DOCUMENTS)} documents are whole, and the search has {len(index)} places")
