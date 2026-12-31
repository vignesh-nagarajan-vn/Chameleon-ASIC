"""Compare the assembler in the page (asm.mjs) with tools/chameleon/asm.py.

    python3 playground/test_asm.py [SEED]

Three sets of sources: every .cham file of the repo, those files and random
lines with random damage, and one source per rule at its limits. Both must
accept the same sources and give the same words, labels, wrap, source lines and
engine configuration, or refuse them with the same message and line. Then the
port is broken on purpose, one rule at a time, and this comparison has to
notice every time.
"""
import json
import os
import random
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from chameleon import asm, host

PORT = Path("playground/asm.mjs")
MUTATED = 6000
TOKENS = """nop halt jmp call ret wait set out in mov pull push lane evt ld st add sub and or xor shl shr cmp
always !x x-- !y y-- x!=y pin !pin osre !osre z !z c !c t !t flag !flag lane !lane txe rxf edge pattern ticks
timeout consume pins pindirs x y null pc isr osr crc cycles status tmo lsel block noblock sel mode reset emit line
rx tx both none preset a b arm normal se0 idle active sig clr irq xy side [1] [31] [32] [ ] , + - ~ :: ! ++ ; //
.program .side_set .wrap_target .wrap .word .foo loop: loop start: 9x: 0 1 2 3 7 8 15 31 32 33 255 256 1023 1024
-1 -32768 -32769 65535 65536 0x7fff 0x8000 0xFFFFFFFF 0x100000000 -0x80000000 -0x80000001 0b101 0b102 0o17 0o18
1_000 0x _ 99999999999999999999 [x] [y++] [x++ + 3] [y - 1023] [x + 1024] [loop] [1023]""".split()
# What the grammar in asm.py lists, with an operand of each kind to fill in.
FORMS = """nop|halt|jmp C, A|jmp A|call C, A|call A|ret|ret C|wait P pin I|wait P edge I T|wait P pattern T|wait P flag I consume T
wait P lane I T|wait ticks T|wait P ticks|set pins, B, B|set pindirs, B, B|set x, W|set y, W|out O, N|in S, N|mov D, VM
pull block|pull noblock|push block|push noblock|lane sel P|lane mode M|lane crc reset R|lane crc reset R preset Q|lane crc emit
lane line L|lane rx arm|evt E B|U G, W|U G, G|ld J, [A]|ld J, [G + H]|ld J, [G++ - H]|st K, [A]|st K, [G]|st K, [G++]
st K, [G - loop]|.word F|.word loop""".replace("\n", "|").split("|")


def expand(rng, form):
    """A form with its capital letters filled in, mostly within the limits."""
    pick = lambda text: rng.choice(text.split())
    number = lambda low, high: rng.choice(["%d", "0x%x", "%d", "0b{:b}"]).replace("0b{:b}", "%d") % rng.choice(
        [low, high, rng.randint(low, high), rng.randint(low, high)] + ([high + 1] if rng.random() < .1 else []))
    idx = lambda: number(0, 7)
    table = {
        "C": lambda: rng.choice(["always", "!x", "x--", "!y", "y--", "x!=y", "osre", "!osre", "z", "!z", "c", "!c", "t",
                                 "!t", "txe", "rxf"] + [c + " " + idx() for c in ("pin", "!pin", "flag", "!flag", "lane", "!lane")]),
        "A": lambda: rng.choice(["loop", "start", number(0, 1023)]), "P": lambda: number(0, 1), "I": idx,
        "T": lambda: rng.choice(["", "timeout"]), "B": lambda: number(0, 255), "W": lambda: number(-32768, 65535).replace("0x-", "-0x"),
        "O": lambda: pick("pins pindirs x y null lane pc isr"), "N": lambda: number(1, 32),
        "S": lambda: pick("pins x y null lane crc osr cycles"), "D": lambda: pick("pins pindirs x y isr osr pc tmo lsel"),
        "V": lambda: rng.choice(["", "", "~", "!", "::", ":: ", "~ "]), "M": lambda: number(0, 0x7FFF),
        "R": lambda: rng.choice(["tx", "rx", "both", "none", number(0, 7)]), "Q": lambda: pick("a b 0 1"),
        "L": lambda: rng.choice(["normal", "se0", "idle", "active", number(0, 3)]), "E": lambda: pick("sig clr irq"),
        "U": lambda: pick("add sub and or xor shl shr cmp"), "G": lambda: pick("x y"), "J": lambda: pick("x y xy osr isr pc"),
        "K": lambda: pick("x y xy osr isr pins cycles"), "H": lambda: rng.choice(["loop", number(0, 1023)]),
        "F": lambda: number(-0x80000000, 0xFFFFFFFF).replace("0x-", "-0x"),
    }
    if form.startswith("mov"):
        table["M"] = lambda: pick("pins x y null isr osr status cycles lane")
    return "".join(table[c]() if c in table else c for c in form)


def program(rng):
    """A program of random lines that is mostly right."""
    side = rng.randrange(4)
    lines = [".program p%d" % rng.randrange(9), ".side_set %d" % side]
    count = rng.randrange(1, 14)
    marks = {rng.randrange(count): "loop:", rng.randrange(count): "start:"}
    target, wrap = sorted(rng.choices(range(count + 1), k=2))
    for k in range(count):
        if k == target and rng.random() < .7:
            lines.append(".wrap_target")
        line = expand(rng, rng.choice(FORMS))
        if not line.startswith(".") or rng.random() < .03:
            if side and rng.random() < .4:
                line += " side %d" % rng.randrange(1 << side)
            if rng.random() < .4:
                line += " [%s]" % rng.choice(["0", "1", "31", "0x1f", str(rng.randrange(32))])
        if rng.random() < .1:
            line = line.upper().replace("LOOP", "loop").replace("START", "start")
        mark = marks.get(k, "")
        lines += [mark + " " + line] if rng.random() < .5 else [mark, "    " + line + rng.choice(["", " ; note", " // note"])]
        if k + 1 == wrap and rng.random() < .7:
            lines.append(".wrap")
    if "loop:" not in marks.values():
        lines.append("loop: nop")
    return "\n".join(lines)


def damage(rng, source):
    lines = source.split("\n")
    for _ in range(rng.choice([1, 1, 1, 2, 4])):
        k = rng.randrange(len(lines))
        line, kind = lines[k], rng.randrange(9)
        if kind == 0:
            del lines[k]
            lines = lines or [""]
        elif kind == 1:
            lines.insert(k, lines[rng.randrange(len(lines))])
        elif kind == 2:
            j = rng.randrange(len(lines))
            lines[k], lines[j] = lines[j], lines[k]
        elif kind == 3:
            lines[k] = line + " " + rng.choice(TOKENS)
        elif kind == 4 and line:
            j = rng.randrange(len(line))
            lines[k] = line[:j] + rng.choice(["", rng.choice("0189xyzXY[],;:/.-+~! \t\r\x0b\x1c_'\"\\#\u00a0")]) + line[j + 1:]
        elif kind == 5:
            lines.insert(k, "    " + expand(rng, rng.choice(FORMS)))
        elif kind == 6:
            lines.insert(k, " ".join(rng.choice(TOKENS) for _ in range(rng.randrange(1, 5))))
        else:
            words = line.split(" ")
            words[rng.randrange(len(words))] = rng.choice(TOKENS)
            lines[k] = " ".join(words)
    return "\n".join(lines)


def edges():
    """One source for each rule that random damage could miss."""
    p = ".program p\n"
    body = ["nop\n" * n for n in (1023, 1024, 1025)]
    texts = ["", "\n\n", "; only a comment", "nop", "loop:", ".program", ".program 9", ".program a b", p, p + ".wrap", p + "[3]",
             p + "side 1", p + "[3]]", p + "nop ]", p + "ld x, 3]", p + "ld x, [3", p + "ld x, [3] [4]", p + "ld x, [3] [32]",
             p + "ld x, []", p + "ld x, [x+]", p + "ld x, [xx]", p + "xx: ld x, [xx]", p + "x: ld x, [x]", p + "ld , [3]", p + "ld",
             p + "st pc, [3]", p + "ld pins, [3]", p + "ld x, [x\t+ 1]", p + "ld x, [x++ - 1023]", p + "ld x, [y -1]",
             p + "ld x, [x + -5]", p + "ld x, [x - -5]", p + "nop\n" + p + "nop", p + p + "nop", p + "nop\n" + p,
             p + "a:\na: nop", p + "a: b: c: jmp b", p + "constructor: jmp constructor", p + "jmp constructor", p + "jmp toString",
             p + "lane crc reset constructor", p + "constructor", p + ".wrap_target\n.wrap_target\nnop", p + "nop\n.wrap\n.wrap",
             p + "nop\n.wrap\n.wrap_target\nnop", p + "nop\n.wrap_target", p + "nop\n.side_set 1", p + ".side_set 4\nnop",
             p + ".side_set 3\nnop side 7", p + ".side_set 3\nnop side 8", p + ".side_set 1\nnop side -1", p + "nop side 0",
             p + ".side_set 0\nnop side 0", p + ".side_set 1\nnop side 0 side 1", p + ".side_set 1\n.word 3 side 0", p + ".word 3 [1]",
             p + ".word", p + ".word nosuch", p + "a: .word a", p + "wait 1", p + "wait", p + "wait pin 1", p + "wait 2 pin 1",
             p + "wait 1 pin", p + "wait 1 pin 8", p + "wait 1 pin 1 timeout timeout", p + "wait 1 flag 1 consume consume",
             p + "wait 1 pin 1 consume", p + "wait ticks timeout", p + "pull", p + "push", p + "push  BLOCK ", p + "pull block noblock",
             p + "set", p + "set pins, 1", p + "set x, 1, 2", p + "set x, -32769", p + "set x, 65536", p + "out pins, 0", p + "out pins, 33",
             p + "out pins, 32", p + "in crc, 32", p + "mov x, ~ y", p + "mov x, ~~y", p + "mov x, ~\ty", p + "mov x, :: y", p + "mov x, ::\ty", p + "mov x,\t::y", p + "mov x, : : y", p + "mov x, x y",
             p + "[3] nop", p + ".side_set 1\nside 1", p + ".side_set 1\nnop\n  side 1 [3] ; x", p + "nop\n\n[3]", p + "a: [3]", p + "nop [ 3 ]", p + "nop[3]", p + "lane", p + "lane crc",
             p + "lane sel", p + "lane sel 2", p + "lane mode 0x8000", p + "lane crc reset", p + "lane crc reset 4 preset b",
             p + "lane crc reset rx preset c", p + "lane crc reset rx presets b", p + "lane crc emit 1", p + "lane line 4", p + "lane rx",
             p + "evt sig", p + "evt foo 1", p + "evt irq 256", p + "add z, 1", p + "add x", p + "add x, z", p + "jmp", p + "jmp ,", p + "jmp a, b, c",
             p + "jmp pin, 0", p + "jmp x-- 1, 0", p + "jmp zz, 0", p + "jmp 1024", p + "jmp -1", p + "jmp 0x", p + "jmp +5", p + "jmp 1__0",
             p + "ret x, y", p + "nop 1", p + "halt halt", p + "'\"", p + "\"", p + "'", p + "a'b\"", p + "\\", p + "\x01", p + "\x7f",
             p + ".foo", p + ".PROGRAM q\nnop", p + "nop\r", p + "a:\rnop\rnop", p + "nop // x ; y", p + "nop / x", p + "nop\x0b[1]",
             p + "set x, 99999999999999999999", p + "set x, 9007199254740993", p + "set x, -9007199254740993", p + "SET X, 0XaB",
             p + "\ufeffnop", p + "nop\u0085", p + "nop\x1f"] + [p + b for b in body]
    return [(t, b) for t in texts for b in (0, 5)] + [(p + "a: jmp a\nld x, [a]", 1022), (p + "nop\nnop\nnop", 1022)]


SETTINGS = [dict(div=256, outRight=True, inRight=True, autopull=False, autopush=False, pullBits=32, pushBits=32,
                 sideBase=0, outBase=0, inBase=0),
            dict(div=0xABCDEF, outRight=False, inRight=True, autopull=True, autopush=False, pullBits=8, pushBits=16,
                 sideBase=7, outBase=5, inBase=3),
            dict(div=0x500, outRight=True, inRight=False, autopull=False, autopush=True, pullBits=16, pushBits=8,
                 sideBase=2, outBase=1, inBase=6)]
NAMES = dict(outRight="out_right", inRight="in_right", pullBits="pull_bits", pushBits="push_bits", sideBase="side_base",
             outBase="out_base", inBase="in_base")


def reference(case):
    source, base, settings = case
    try:
        found = asm.assemble(source, base)
    except asm.AsmError as e:
        return {"error": str(e)}
    except IndexError as e:                 # a fault of asm.py, for example on a line with only "[3]"
        at = e.__traceback__
        while at.tb_frame.f_code.co_name != "assemble":
            at = at.tb_next
        return {"error": None, "line": at.tb_frame.f_locals["ln"]}
    keywords = {NAMES.get(k, k): v for k, v in settings.items()}
    return [{"name": p.name, "base": p.base, "words": p.words, "srcLines": p.src_lines, "labels": p.labels,
             "sideCount": p.side_count, "wrapBottom": p.wrap_bottom, "wrapTop": p.wrap_top, "config": host.cfg_words(p.config(), **keywords)} for p in found]


def same(want, got):
    if isinstance(got, dict) != isinstance(want, dict):
        return False
    if isinstance(want, list):
        return want == got
    # A refusal is the port's own error, with the message of asm.py and the line
    # in it, or null. Where asm.py crashes, the port names the line of the crash.
    if got["kind"] != "AsmError":
        return False
    if want["error"] is None:
        return (got["error"], got["line"]) == ("line %d: missing instruction" % want["line"], want["line"])
    line = re.match(r"line (\d+):", want["error"])
    return (got["error"], got["line"]) == (want["error"], int(line[1]) if line else None)


def differences(port, cases_path, cases, wants):
    done = subprocess.run(["node", "playground/asm_check.mjs", str(port), str(cases_path)], capture_output=True, text=True)
    if done.returncode:
        return [(None, done.stderr.strip()[-300:], None)]
    got = json.loads(done.stdout)
    assert len(got) == len(wants)
    return [(c, w, g) for c, w, g in zip(cases, wants, got) if not same(w, g)]


# One rule of the port broken at a time: (old text, new text).
BREAKS = [
    ("& 31;      // 32 is written as 0", "& 63;"),
    ("cmp: 23, halt: 30", "cmp: 23, halt: 31"),
    ("'z', '!z', 'c', '!c'", "'!z', 'z', 'c', '!c'"),
    ("'isr', 'osr', 'status', 'cycles',", "'osr', 'isr', 'status', 'cycles',"),
    ("COND_USES_IDX = [6, 7, 16, 17, 18, 19]", "COND_USES_IDX = [6, 7, 16, 17, 18]"),
    ("delay << 22", "delay << 23"),
    ("Number(side) << 18", "Number(side) << 17"),
    ("num(token, -32768, 0xFFFF", "num(token, -32767, 0xFFFF"),
    ("(cur.wrapTop ??= addr - 1)", "(cur.wrapTop ??= addr)"),
    ("wrapTop = addr - 1;", "wrapTop = addr;"),
    ("if (tail[0] === '-') off = -off;", ""),
    ("head.endsWith('++') << 12", "head.endsWith('++') << 11"),
    ("if (t[4] === 'b' || t[4] === '1') a |= 4;", "if (t[4] === 'b') a |= 4;"),
    ("addr <= PROGRAM_WORDS", "addr < PROGRAM_WORDS"),
    ("side < 1 << program.sideCount", "side <= 1 << program.sideCount"),
    ("value * base + BigInt(digit)", "BigInt(Number(value * base) + digit)"),
    ("!cur.labels.has(label)", "true"),
    ("const mem = ['ld', 'st']", "const mem = ['ld']"),
    (".split('//')[0]", ""),
    ("if (w === 'timeout' && !timeout) timeout = 1;", "if (w === 'timeout') timeout = 1;"),
    ("mask << 8 | num(ops[2]", "mask << 8 | num(ops[1]"),
    ("s.outRight | s.inRight << 1", "s.inRight | s.outRight << 1"),
    ("{32: 0, 8: 1, 16: 2}", "{32: 0, 8: 2, 16: 1}"),
    ("p.program.srcLines.push(p.number)", "p.program.srcLines.push(p.number + 1)"),
    ("e.at(p.number)", "e.at(p.number + 1)"),
    ("replaceAll(' ', '').toLowerCase()", "replace(GAPS, '').toLowerCase()"),
    ("line = null;", "line = 0;"),
    ("expect(body, 'missing instruction');", "if (!body) return 0;"),
]


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    rng = random.Random(seed)
    files = [p for p in sorted(Path(".").rglob("*.cham")) if not {"dist", ".build"} & set(p.parts)]
    texts = [p.read_text() for p in files]
    settings = lambda: rng.choice(SETTINGS)
    cases = [(t, base, s) for t in texts for base, s in ((0, SETTINGS[0]), (17, SETTINGS[1]))]
    cases += [(t, b, settings()) for t, b in edges()]
    small = [t for t in texts if t.count("\n") < 90]
    for k in range(MUTATED):
        source = program(rng) if k % 2 else rng.choice(small)
        cases.append((damage(rng, source) if k % 4 != 1 else source, rng.choice([0, 0, 40]), settings()))
    wants = [reference(c) for c in cases]
    # An experiment may have a directive of its own, which its script takes out first. Both assemblers refuse it alike.
    whole = [isinstance(w, list) for w in wants[:2 * len(files)]]
    assert all(ok for ok, p in zip(whole, (p for p in files for _ in range(2))) if p.parts[0] != "experiments")
    good = sum(isinstance(w, list) for w in wants[-MUTATED:])
    crashes = sum(isinstance(w, dict) and w["error"] is None for w in wants)
    assert MUTATED * .2 < good < MUTATED * .8, "the random sources are nearly all right or all wrong"

    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary, "cases.json")
        path.write_text(json.dumps(cases))
        wrong = differences(PORT, path, cases, wants)
        for case, want, got in wrong[:5]:
            print("FAIL", json.dumps(case)[:1500] if case else "", "\n  asm.py", json.dumps(want)[:300], "\n  asm.mjs", json.dumps(got)[:300])
        if wrong:
            sys.exit(f"{len(wrong)} differences")
        total = sum(len(p["words"]) for w, ok in zip(wants, whole) if ok for p in w)
        print(f"PASS asm.mjs is asm.py on {len(files)} files, {whole.count(False) // 2} of them refused ({total // 2} words), {MUTATED} random sources "
              f"({good} accepted, {MUTATED - good} refused) and {len(edges())} edge cases, messages included"
              + (f"; asm.py itself crashed on {crashes}" if crashes else ""))

        text = PORT.read_text()

        def caught(number):
            old, new = BREAKS[number]
            assert text.count(old) == 1, f"no single place for the break {old!r}"
            port = Path(temporary, f"broken{number}.mjs")
            port.write_text(text.replace(old, new))
            return len(differences(port, path, cases, wants))

        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            counts = list(pool.map(caught, range(len(BREAKS))))
        missed = [BREAKS[k][0] for k, n in enumerate(counts) if not n]
        if missed:
            sys.exit(f"FAIL these breaks went unnoticed: {missed}")
        print(f"PASS all {len(BREAKS)} breaks of the port were caught, the least visible by {min(counts)} cases")


if __name__ == "__main__":
    main()
