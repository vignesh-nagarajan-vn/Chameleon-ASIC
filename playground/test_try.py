"""Check the editor of the page: its starts, its edits, and what it says when a
program does nothing. Run after playground/build.sh.

Every run goes through the bundle under Node, as in the page, and through:
- Hardcaml's own simulator, which must give the same pins on every clock;
- the golden model (tools/chameleon/model.py), which must give the same levels
  and output enables of engine 0 on every clock, and the same RX words. It gets
  Python's assembly of the source, not the page's;
- sigrok, which must read the bytes that the page reads.
"""
import base64
import json
import os
import random
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor

from chameleon import asm, model, oracle

HZ = 60_000_000
STARTS = {s["id"]: s for s in json.load(open("playground/dist/starts.json"))}
# Clocks from the last SCK rise of a host write to its effect in the chip: two
# synchronizer flops and the edge detector.
WRITE = 3


def node(cases):
    """Results in order. Split over processes, one browser-like run each."""
    parts = min(4, os.cpu_count() or 1)

    def go(k):
        done = subprocess.run(["node", "playground/try_run.mjs"], input=json.dumps(cases[k::parts]),
                              capture_output=True, text=True, check=True)
        return [json.loads(line) for line in done.stdout.splitlines()]

    with ThreadPoolExecutor(parts) as pool:
        lists = list(pool.map(go, range(parts)))
    return [lists[k % parts][k // parts] for k in range(len(cases))]


def case(start, **changes):
    s = {**STARTS[start], **changes}
    for k in ("settings", "decode"):
        s[k] = {**STARTS[start].get(k, {}), **changes.get(k, {})}
    edits = s.pop("with_edits", [])
    return {"start": s, "edits": edits}


def hardcaml(run):
    want = subprocess.run(["playground/.build/replay"], input=base64.b64decode(run["inputs"]),
                          stdout=subprocess.PIPE, check=True).stdout
    pads = base64.b64decode(run["outputs"])
    assert bytes(b for k, b in enumerate(pads) if k % 4 < 3) == want, "chip.js differs from Hardcaml"


def golden(run):
    """Compare engine 0's pins with the model. Returns the number of clocks."""
    form = run["form"]
    programs = asm.assemble(form["source"])
    words = [w for p in programs for w in p.words]
    assert words == run["words"]
    s = form["settings"]
    m = model.Model()
    first = run["start"] - 40
    m.cycle = first
    pushes = {p["at"] + WRITE - 1: p["word"] for p in run["pushes"]}
    for at in [a for a in pushes if a < first]:
        assert m.host_push(0, pushes[at])
    m.load(words)
    m.engines[0].cfg.apply_program(programs[form["program"]])
    m.engines[0].cfg.update(
        div=s["div"], out_right=int(s["outRight"]), in_right=int(s["inRight"]), autopull=int(s["autopull"]),
        autopush=int(s["autopush"]), pull_bits=s["pullBits"], push_bits=s["pushBits"], side_base=s["sideBase"],
        out_base=s["outBase"], in_base=s["inBase"])
    pins = base64.b64decode(run["inputs"])
    outputs = struct.unpack("<%dI" % (len(pins) // 2), base64.b64decode(run["outputs"]))
    pops = {at + WRITE - 1 for at in run["pops"]}
    received, changes, last = [], 0, None
    for clock in range(first, run["start"] + run["clocks"]):
        if clock == run["start"] + WRITE:
            m.start(0)
        if clock in pushes and clock >= first:
            assert m.host_push(0, pushes[clock]), "the model's TX FIFO is full"
        m.pad_in[0] = pins[2 * clock + 1]
        if clock in pops:
            received.append(m.host_pop(0))
        m.step()
        got = (outputs[clock] >> 8 & 255, outputs[clock] >> 16 & 255)
        want = m.pad_out(0)
        if want != got:
            raise AssertionError(f"clock {clock - run['start']}: the model has {want}, the page's chip {got}")
        changes += got != last
        last = got
    seen = [r["word"] for r in run["rx"]]
    assert received == seen[:len(received)] and len(received) == sum(at < clock for at in pops), (received, seen)
    return run["start"] + run["clocks"] - first, changes


def level(run, pin):
    """One pin of the run as a list of levels, one per clock."""
    edges, out = run["pins"][pin], []
    for (t, v), (after, _) in zip(edges, edges[1:] + [(run["clocks"], 0)]):
        out += [v & 1] * (after - t)
    return out


def sigrok_uart(line, rate, baud, parity="none", msb=False):
    options = {"baudrate": baud, "data_bits": 8, "parity": parity, "stop_bits": 1.0,
               "bit_order": "msb-first" if msb else "lsb-first"}
    data, bad = [], []
    for start, _, packet in oracle.decode("uart", line, rate, {"rx": 0}, options):
        if packet[0] == "FRAME":
            data.append((packet[2][0], packet[2][1]))
    return data


def check_runs():
    """Every start, every set of edits, and settings no start uses."""
    rng = random.Random(1)
    sets = [[e for k, e in enumerate(("parity", "msb", "cts")) if mask >> k & 1] for mask in range(8)]
    cases = [case(s) for s in STARTS] + [case("uart", with_edits=e, tx="0x55 0xA3 'x' 0x80") for e in sets[1:]]
    cases += [case("uart", tx=" ".join(str(rng.randrange(256)) for _ in range(6)), us=400, with_edits=e)
              for e in (["parity"], [], ["parity", "msb"])]
    cases += [case("spi", tx=" ".join(str(rng.randrange(256)) for _ in range(5)), us=130,
                   settings={"div": 1600, "outRight": right, "inRight": right, "pullBits": 8},
                   decode={"msb": not right}) for right in (False, True)]
    cases += [case("uart", settings={"sideBase": k, "outBase": k}, decode={"pin": k},
                   source=STARTS["uart"]["source"].replace("set pindirs, 1, 1", "set pindirs, 255, 255"))
              for k in (3, 7)]
    cases += [case("receive", pull=0, inputs=[{"pin": 0, "kind": "bits", "value": "1 0 1010 0110 1 11 0 1111 0000 0 0 1",
                                               "rate": 4, "repeat": False}])]
    cases += [case("race", tx="0x%04X 0x%04X 0x%04X" % tuple(rng.getrandbits(16) for _ in range(3)), us=330)]
    results = node(cases)
    clocks = changes = 0
    for c, run in zip(cases, results):
        assert "error" not in run, run
        n, moved = golden(run)
        clocks += n
        changes += moved
        form = run["form"]
        d, tx = form["decode"], [w for w in run["pushes"]]
        values = [w["value"] for w in run["decoded"]]
        if d["kind"] == "uart":
            judged = sigrok_uart(level(run, d["pin"]), HZ, d["baud"], d["parity"], d["msb"])
            assert judged == [(w["value"], not w["bad"]) for w in run["decoded"]], (judged, run["decoded"])
        if form["source"] == STARTS["spi"]["source"]:
            lines = [level(run, k) for k in (0, 1, 3)]
            samples = [a | b << 1 | c << 2 for a, b, c in zip(*lines)]
            options = {"bitorder": "msb-first" if d["msb"] else "lsb-first"}
            packets = oracle.decode("spi", samples, HZ, {"clk": 0, "mosi": 1, "cs": 2}, options)
            assert values == [p[2][1] for p in packets if p[2][0] == "DATA"] == [w["word"] for w in tx]
            got = [r["word"] for r in run["rx"]]
            assert (got if d["msb"] else [w >> 24 for w in got]) == values, (got, values)
        if c["start"]["id"] == "race":
            check_race(run)
        if c["start"]["id"] == "uart":
            mirrored = not form["settings"]["outRight"]
            sent = [int("{:08b}".format(w["word"])[::-1], 2) if mirrored else w["word"] for w in tx]
            assert values == sent[:len(values)] and len(values) >= len(sent) - 1 > 1, (values, sent)
        if c["start"]["id"] == "receive" and d["kind"] == "uart" and "pull" not in c["start"]:
            assert bytes(r["word"] for r in run["rx"]) == b"Hello"
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(hardcaml, results))
    print(f"PASS {len(cases)} programs from the editor are Hardcaml on every clock, and the golden model on "
          f"{clocks} clocks with {changes} pin changes; sigrok reads the same UART and SPI bytes")
    return results


def check_race(run):
    """A receiver of the made-up protocol, written from the comment in race.cham."""
    a, b = level(run, 0), level(run, 1)
    step = 2 * 4 * run["form"]["settings"]["div"] / 256
    digits, k = [], 1
    while k < len(a):
        if a[k] and not a[k - 1]:
            assert b[k] and not b[k - 1], "the wires do not rise together"
            widths = [next(i for i in range(k, len(w)) if not w[i]) - k for w in (a, b)]
            lengths = [round(w / step) for w in widths]
            assert all(abs(w - n * step) <= 4 for w, n in zip(widths, lengths)) and sum(lengths) == 17, widths
            digits.append(lengths[0] - 1)
            k += max(widths)
        k += 1
    sent = [w["word"] >> s & 15 for w in run["pushes"] for s in (12, 8, 4, 0)]
    assert digits == sent and len(sent) >= 8, (digits, sent)


def check_decoders():
    """The page's decoders on made-up lines, some of them damaged."""
    rng = random.Random(2)
    cases, lines = [], []
    for _ in range(150):
        parity, msb = rng.choice(["none", "even", "odd"]), rng.random() < .4
        line = [1] * 40
        for _ in range(rng.randrange(1, 6)):
            value = rng.randrange(256)
            bits = [0] + [value >> k & 1 for k in range(8)]
            if parity != "none":
                bits.append((sum(bits) + (parity == "odd") + (rng.random() < .2)) % 2)
            bits.append(int(rng.random() > .15))
            line += [b for b in bits for _ in range(16)] + [1] * rng.choice([16, 20, 45])
        lines.append(("uart", line, parity, msb))
        cases.append({"edges": [edges_of(line)], "end": len(line), "decode": {"kind": "uart", "bit": 16, "parity": parity, "msb": msb}})
    for _ in range(150):
        mode, msb = rng.randrange(4), rng.random() < .5
        idle, phase = mode >> 1, mode & 1
        sck, data, cs = [idle] * 9, [0] * 9, [1] * 9
        for _ in range(rng.randrange(1, 4)):
            for _ in range(rng.choice([8, 8, 16, 24, 5])):
                bit = rng.randrange(2)
                half = rng.randrange(2, 5)
                sck += [idle ^ phase] * half + [idle ^ phase ^ 1] * half
                data += [bit] * (2 * half)
                cs += [0] * (2 * half)
            sck += [idle] * 6
            data += [0] * 6
            cs += [0] * 2 + [1] * 4
        lines.append(("spi", [a | b << 1 | c << 2 for a, b, c in zip(sck, data, cs)], mode, msb))
        cases.append({"edges": [edges_of(sck), edges_of(data), edges_of(cs)], "end": len(sck),
                      "decode": {"kind": "spi", "mode": mode, "msb": msb}})
    frames = bad = 0
    for (kind, line, how, msb), found in zip(lines, node(cases)):
        if kind == "uart":
            want = sigrok_uart(line, 16 * 9600, 9600, how, msb)
            got = [(w["value"], not w["bad"]) for w in found]
            bad += sum(not ok for _, ok in want)
        else:
            options = {"cpol": how >> 1, "cpha": how & 1, "bitorder": "msb-first" if msb else "lsb-first"}
            want = [p[2][1] for p in oracle.decode("spi", line, 1_000_000, {"clk": 0, "mosi": 1, "cs": 2}, options)
                    if p[2][0] == "DATA"]
            got = [w["value"] for w in found]
        assert got == want, (kind, how, msb, got, want)
        frames += len(want)
    assert bad > 20
    print(f"PASS the page's UART and SPI decoders are sigrok on {len(lines)} made-up lines, {frames} bytes, {bad} of them damaged")


def edges_of(line):
    return [[0, line[0]]] + [[k, line[k]] for k in range(1, len(line)) if line[k] != line[k - 1]]


HEAD = ".program p\n    set pindirs, 1, 1\n"
LANE = "0x1200 0x3C00    ; LDIV of lane 0: 60 clocks a bit\n0x1108 0x2020    ; uio[0] from lane 0\n"
# Source, other fields, and what the page has to say. The first is a refusal.
SAYS = [
    (".program p\n    nop\n    sett x, 1", {}, "line 3: unknown instruction 'sett'"),
    (".program p\n    jmp nowhere", {}, "line 2: unknown label 'nowhere'"),
    (".program p\n" + "    nop\n" * 1025, {}, "line 1026: program memory full (1024 words)"),
    ("", {}, "There is no program yet"),
    (".program p", {}, "program 'p' is empty"),
    (HEAD, {"tx": "0x1 zz"}, '"zz" is not a number'),
    (HEAD, {"tx": "'open"}, "a quote is not closed"),
    (HEAD, {"tx": "1 " * 300}, "at most 256"),
    (HEAD, {"writes": "0x1200"}, "Other registers, line 1"),
    (HEAD, {"inputs": [{"pin": 1, "kind": "bits", "value": "012", "rate": 1}]}, "Input pin 1: enter 0, 1 and z"),
    (HEAD, {"inputs": [{"pin": 1, "kind": "bits", "value": "01", "rate": 1}] * 2}, "Input pin 1 has two signals"),
    (HEAD, {"inputs": [{"pin": 1, "kind": "wire", "value": "1", "rate": 1}]}, "another pin"),
    # From here on the program runs.
    (HEAD + "loop: jmp loop", {}, "endless loop"),
    (HEAD + "loop: jmp loop", {}, "seen only at line 3"),
    (HEAD + "    pull block", {}, "waits for a TX word at line 3, and there are none"),
    (HEAD + "    wait 1 edge 2", {}, "waiting for pin 2 to rise. The pin is 1, at line 3. No input pin has a signal yet"),
    (HEAD + "    wait 0 pin 5", {"inputs": [{"pin": 1, "kind": "bits", "value": "0", "rate": 1}]}, "waiting for pin 5 to be 0. The pin is 1"),
    (HEAD + "    wait 1 flag 3", {}, "event flag 3 to be 1"),
    (HEAD + "    out lane, 8", {"settings": {"autopull": False}}, "waits for its lane at line 3"),
    (HEAD + "    set pins, 1, 1\n    halt", {}, "The program ended with halt at line 4"),
    (HEAD + "a:  call a", {}, "calls can be two deep"),
    (HEAD + "    ret", {}, "ret without a call"),
    (HEAD + "    .word 0xFFFFFFFF", {}, "halted at line 3: this word is not an instruction"),
    (HEAD + "    jmp 900", {}, "endless loop"),
    (".program p\nl:  set pins, 1, 1\n    set pins, 1, 0\n    jmp l", {}, "Add set pindirs, 1, 1 at the top"),
    (".program p\nl:  nop\n    jmp l", {}, "No pin became an output"),
    (HEAD + "    set pins, 1, 1\n    halt", {"tx": "1 2 3"}, "took none of the 3 TX words"),
    (HEAD + "l:  pull block [31]\n    set pins, 1, 1\n    jmp l", {"tx": "1 2 3 4 5 6", "us": 5, "settings": {"div": 0x4000}},
     "TX words in this time. Give it a longer run time"),
    (HEAD + "l:  set pins, 1, 1 [9]\n    jmp l", {"inputs": [{"pin": 0, "kind": "bits", "value": "0", "rate": 1}]}, "against each other"),
    (HEAD + "l:  in x, 8\n    push noblock\n    in x, 8\n    push noblock\n    in x, 8\n    push noblock\n    jmp l", {}, "push noblock dropped"),
    (HEAD + "    evt irq 7\n    halt", {}, "host interrupt with code 7"),
    (HEAD + "    wait 1 lane 2", {}, "a status bit of its lane"),
]


def check_words():
    cases = [{"start": {"source": source, **more}} for source, more, _ in SAYS]
    # Two programs in one source, and the second one is chosen.
    cases.append({"start": {"source": HEAD + "    halt\n.program q\n    set pindirs, 2, 2\n    set pins, 2, 0\n    halt", "program": 1}})
    # A lane needs registers that have no field of their own.
    lane = open("programs/lane_uart/lane_uart_tx.cham").read()
    cases.append({"start": {"source": lane, "tx": "0x2C2 0x24C", "writes": LANE, "us": 40,
                            "decode": {"kind": "uart", "pin": 0, "baud": 1_000_000}}})
    # The largest job: 1,024 words and the longest run, with the most edges.
    big = HEAD + "l:  set pins, 1, 1\n    set pins, 1, 0\n    jmp l\n" + "    .word 0\n" * 1020
    cases.append({"start": {"source": big, "us": 5000}})
    # A run of nothing but input edges must not grow without end either.
    cases.append({"start": {"source": HEAD + "    halt", "us": 5000, "inputs": [
        {"pin": k, "kind": "bits", "value": "01", "rate": .05, "repeat": True} for k in range(1, 8)]}})
    results = node(cases)
    for (source, _, want), got in zip(SAYS, results):
        said = got.get("error") or " | ".join(n["text"] for n in got["notes"])
        assert want in said, f"{source!r}: {said}"
        assert "error" in got or got["notes"], source
    two, lanes, big, busy = results[len(SAYS):]
    assert [v & 1 for _, v in two["pins"][1]][-1] == 0 and not any(v & 2 for _, v in two["pins"][0]), two["pins"][:2]
    assert [w["value"] for w in lanes["decoded"]] == [0x61, 0x26], lanes["decoded"]
    judged = sigrok_uart(level(lanes, 0), HZ, 1_000_000)
    assert judged == [(0x61, True), (0x26, True)], judged
    assert len(big["words"]) == 1024 and big["clocks"] == 300_000 and "still running" in big["notes"][0]["text"], big["notes"]
    print(f"PASS {len(SAYS)} faulty or silent programs, each with its reason; two programs in one source; a lane; "
          f"the largest job, {big['total']} clocks, in {big['seconds']:.1f} s")


if __name__ == "__main__":
    check_runs()
    check_decoders()
    check_words()
