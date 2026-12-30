"""Which nets switched in each clock, from the VCD of replay.v."""
import re

PERIOD, RISE = 16_000, 8_000                              # ps: clock k rises at k * PERIOD + RISE


def names_of(line):
    """The names behind one $var line, the highest bit first: one, or one for each bit of a vector."""
    _, _, width, ident, name, *rest = line.split()
    name = name.lstrip('\\')
    if int(width) == 1:
        return ident, [name + (rest[0] if rest[0] != '$end' else '')]
    return ident, [f'{name}[{k}]' for k in reversed(range(int(width)))]


def switched(path, values=False):
    """{clock: [net, ...]}. A net switched in clock k if its value just before the edge of clock k + 1 is not the
    one from just before the edge of clock k. So the clock itself does not count, nor what goes up and down
    within one clock. With values=True: {clock: {net: its new value}} and the values before the first clock."""
    names, now, before, out = {}, {}, {}, {}
    clock, start = None, {}
    with open(path) as f:
        for line in f:
            head = line[0]
            if head == '$':
                if line.startswith('$var'):
                    ident, bits = names_of(line)
                    names.setdefault(ident, []).append(bits)
                elif line.startswith('$dumpoff'):         # after this, every net gets an x
                    break
            elif head == '#':
                k = (int(line[1:]) - RISE) // PERIOD
                if k != clock:
                    hits = {n: now[n] for n, v in before.items() if now[n] != v}
                    if clock is not None and hits:
                        out[clock] = hits if values else sorted(hits)
                    before.clear()
                    clock = k
            elif head in '01xzb':
                text, ident = line[1:].split() if head == 'b' else (head, line[1:].strip())
                for bits in names[ident]:
                    for n, v in zip(bits, text.rjust(len(bits), '0' if text[0] == '1' else text[0])):
                        if now.get(n) != v:
                            if now.get(n, 'x') not in 'xz':
                                before.setdefault(n, now[n])
                            else:                         # the dump begins with an x for every net
                                start[n] = v
                            now[n] = v
    hits = {n: now[n] for n, v in before.items() if now[n] != v}
    if hits:
        out[clock] = hits if values else sorted(hits)
    return (out, start) if values else out
