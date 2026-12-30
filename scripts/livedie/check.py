"""Numbers from the DEF and the VCD for the check of the page (playground/test_die.mjs), read a second time by code
that shares nothing with layout.py and vcd.py. make.py writes them to playground/die/checks.json.

For the DEF: how many nets it has without those of the clock, and a hash of their names with the length of their
wire. For a VCD: a hash of which nets switched, clock by clock. The page's data has to give the same hashes."""
import hashlib
import re

CLOCK = re.compile(r'clk')


def fnv(text):
    h = 0x811c9dc5
    for b in text.encode():
        h = (h ^ b) * 0x01000193 & 0xffffffff
    return h


def of_def(path):
    """(nets, hash of the names). The names are the ones after '- ' in the section NETS."""
    text = open(path).read()
    part = text[re.search(r'^NETS \d+ ;', text, re.M).end():text.index('END NETS')]
    names = sorted(n.replace('\\', '') for n in re.findall(r'^\s*- (\S+)', part, re.M))
    names = [n for n in names if not CLOCK.search(n)]
    return len(names), hashlib.sha256('\n'.join(names).encode()).hexdigest()


def of_vcd(path, spans):
    """A hash over the lines "clock sum", where sum adds a hash of the name of each net that switched. This reader
    keeps all values in one list and compares it before every rising edge with the one before the last."""
    code, value, hashes = {}, [], []
    with open(path) as f:
        for line in f:
            if line.startswith('$var'):
                w = line.split()
                name = w[4].lstrip('\\') + (w[5] if w[5] != '$end' else '')
                bus = re.fullmatch(r'(.*)\[(\d+):0\]', name)
                wires = [f'{bus[1]}[{k}]' for k in range(int(bus[2]), -1, -1)] if bus else [name]
                if len(wires) != int(w[2]):
                    raise SystemExit(f'check.py: {name} has {w[2]} wires')
                code.setdefault(w[3], []).append(range(len(value), len(value) + len(wires)))       # one code can have two names
                value += 'x' * len(wires)
                hashes += [0 if CLOCK.search(n) else fnv(n) for n in wires]
            elif line.startswith('$enddefinitions'):
                break
        sums, old, clock, touched = {}, list(value), None, set()
        for line in f:
            if line[0] == '#':
                time = int(line[1:])
                edge, rest = divmod(time - 8000, 16000)
                if rest == 0:                              # the values just before this edge are complete
                    if clock is not None:
                        s = 0
                        for n in touched:
                            if value[n] != old[n]:
                                if old[n] in '01':
                                    s += hashes[n]
                                old[n] = value[n]
                        sums[clock] = s & 0xffffffff
                    else:
                        old = list(value)
                    touched.clear()
                    clock = edge
            elif line.startswith('$dumpoff'):
                break
            elif line[0] in '01xzb':
                new, name = line[1:].split() if line[0] == 'b' else (line[0], line[1:].strip())
                for wires in code[name]:
                    for n, v in zip(wires, new.rjust(len(wires), '0' if new[0] == '1' else new[0])):
                        value[n] = v
                        touched.add(n)
    text = ''.join(f'{k} {sums.get(k, 0)}\n' for a, b in spans for k in range(a, b))
    return hashlib.sha256(text.encode()).hexdigest()
