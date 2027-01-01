"""Collect what the film draws into demos/video/film/data.json: recorded pins,
the sealed list, the lines of the demos and the scores. Every value is read
from a file of this repository or from a recorded run in demos/video/out.

    python scripts/video/film_data.py
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "playground"))
import recording  # noqa: E402

OUT = ROOT / "demos" / "video" / "out"
RULES = dict(re.findall(r'"(X-\w+)":\s*"([^"]+)"', (ROOT / "playground" / "site.py").read_text(encoding="utf-8")))


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def wave(path, edges=46):
    """The most telling pin of a recording: [[time 0..1, level]...]."""
    changes, length = recording.unpack(path.read_bytes())
    pins = {}
    for clock, (ui, uio_in, uo, uio_out, oe, unknown) in changes:
        uio = uio_out & oe | uio_in & ~oe & 255
        values = [(f"ui{b}", ui >> b & 1) for b in range(5)] + [(f"uo{b}", uo >> b & 1) for b in range(6)] \
            + [(f"uio{b}", uio >> b & 1) for b in range(8)]
        for pin, level in values:
            line = pins.setdefault(pin, [])
            if not line or line[-1][1] != level:
                line.append((clock, level))

    def telling(line):          # a data line has gaps of many lengths, a clock has one
        gaps = [b[0] - a[0] for a, b in zip(line, line[1:])]
        return len({round(g / max(min(gaps), 1)) for g in gaps[1:]}) * min(len(line), 60) if len(line) > 4 else 0
    line = max(pins.values(), key=telling)[1:edges]
    first, last = line[0][0], line[-1][0]
    return [[round((c - first) / (last - first), 4), v] for c, v in line]


def trace(name):
    """The first busy line of a trace figure, as [[time 0..1, level]...]."""
    best = []
    for path in re.findall(r'(?:points|d)="([^"]{60,})"', read(f"docs/images/{name}.svg")):
        x, y, points = 0.0, 0.0, []
        if path[0] in "Mm":
            for op, args in re.findall(r"([MLHVmlhv])([^MLHVmlhv]*)", path):
                n = [float(v) for v in re.findall(r"-?[\d.]+", args)]
                while n:
                    if op in "ML": x, y = n.pop(0), n.pop(0)
                    elif op in "ml": x, y = x + n.pop(0), y + n.pop(0)
                    elif op in "Hh": x = n.pop(0) + (x if op == "h" else 0)
                    else: y = n.pop(0) + (y if op == "v" else 0)
                    points.append((x, y))
        else:
            n = [float(v) for v in re.findall(r"-?[\d.]+", path)]
            points = list(zip(n[::2], n[1::2]))
        if len({p[1] for p in points}) == 2 and len(points) > len(best):
            best = points
    if not best:
        sys.exit(f"film_data.py: no line in {name}.svg")
    low = max(p[1] for p in best)
    out = []
    for x, y in best:
        level = int(y != low)
        if not out or out[-1][1] != level:
            out.append([x, level])
    out = out[:52]
    a, b = out[0][0], out[-1][0]
    return [[round((x - a) / (b - a), 4), v] for x, v in out]


def cast(name):
    text = "".join(json.loads(line)[2] for line in (OUT / f"{name}.cast").read_text(encoding="utf-8").splitlines()[1:] if line)
    return text.replace("\r", "").split("\n")


def author():
    """Where the repaired code of the 24 other bugs was: what is counted, how many, and its color in the film."""
    sums = json.loads(read("demos/author/exam/results.json"))["sums"]
    return [["In the function that sent the byte", sums["sender"], "good"], ["Somewhere on the call stack", sums["stack"], "data"],
            ["In the lines that worked the byte out", sums["chain"], "clock"]]


def main():
    sealed = (ROOT / "docs/prereg/list.txt").read_bytes()
    text = sealed.decode()
    classes = dict(re.findall(r"^(\w+): (I|X-\w+)$", text.split("Classification of every")[1], re.M))
    order = [[m[2], m[3].strip()] for m in re.finditer(r"^(\d+) \| (\w+) \| ([^|]+) \|", text, re.M)]
    programs = []
    for seed, right, total in re.findall(r"^seed (\d+) -\w+: (\d+) of (\d+) lines", read("demos/wire-to-code/lines/results.txt").split("\nFAIL")[0], re.M):
        programs.append([int(seed), int(right), int(total)])
    programs.sort()
    monitor = json.loads((OUT / "monitor.json").read_text(encoding="utf-8"))
    letters = [m.groups() for _, line in monitor["gdb"] if (m := re.match(r"(0x\w+): '(.)' -> '(.)'", line))]
    keep = ("New USB device found, idVendor=1209", "Product: Chameleon", "Manufacturer: Chameleon", "hid-generic", "RESULT")
    data = {
        "hash": hashlib.sha256(sealed).hexdigest(),
        "rules": RULES,
        "names": [[n, c] for n, c in sorted(classes.items())],
        "sealed": order,
        "waves": {n: wave(ROOT / "playground/recordings" / f"{n}.rec") for n, _ in order},
        "traces": {n: trace(f"trace-{n}") for n in ("uart", "i2c", "usb", "can")},
        "beacon": re.search(r"randomness (\w+)", read("docs/draw/order.txt"))[1],
        "drawn": re.findall(r"^\d+ \| (\w+) \| ([ab]) \|", read("docs/draw/order.txt"), re.M),
        "programs": programs,
        "letters": letters,
        "usb": [re.sub(r"^H1: (dmesg )?", "", l) for l in cast("h1") if any(k in l for k in keep)],
        "author": author(),
        "ping": [l for l in cast("h4") if l][:9],
    }
    out = ROOT / "demos/video/film/data.json"
    out.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{out}: {out.stat().st_size} bytes, {len(order)} recordings, {len(classes)} names, "
          f"{sum(p[1] for p in programs)} of {sum(p[2] for p in programs)} lines, {len(letters)} letters")


if __name__ == "__main__":
    main()
