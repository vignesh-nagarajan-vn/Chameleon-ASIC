"""Chips to bits: the line codes that the learner knows, and how it finds out which one
it hears."""
import itertools

from . import checks
IDLE = 48                           # chips of idle that may belong to the last symbols


def flip(chips):
    return chips.translate(str.maketrans('01', '10'))


def edges(chips):
    """1 where a chip differs from the one before it."""
    return '0' + ''.join('01'[a != b] for a, b in zip(chips, chips[1:]))


class Line:
    """A way to read the wire. code: as in sheet.py. cut: where the head ends and the
    fields begin. bits: of every frame. least: how many of them are certain. A frame
    may end with chips at the idle level, which nobody can see: the bits after `least`
    are what they would mean."""

    def __init__(self, code, cut, read, stuff=None, seen=0):
        self.code, self.cut, self.stuff, self.seen, self.risk = code, cut, stuff, seen, 0
        self.bits, self.least = [b for b, _ in read], [n for _, n in read]


def reader(table):
    """For each state: the lengths of its symbols, and symbol -> (bits, next)."""
    k = len(table[0]).bit_length() - 1
    return [(sorted({len(c) for c, _ in row}),
             {c: (format(v, '0%db' % k), after) for v, (c, after) in enumerate(row)}) for row in table]


def read(frame, idle, cut, states, state):
    """(bits, how many are certain), or None if the chips are no symbols."""
    line, place, out, least = frame + str(idle) * IDLE, cut, [], None
    size = len(frame)
    while place < len(line):
        lengths, row = states[state]
        if place >= size and least is None:
            least = len(out)
        for n in lengths:
            found = row.get(line[place:place + n])
            if found:
                break
        else:
            if place < size:
                return None
            break
        out.append(found[0])
        state, place = found[1], place + n
    return ''.join(out), (len(out) if least is None else least) * (len(out[0]) if out else 1)


def prefix(frames):
    """How many chips all frames share."""
    a, b = min(frames), max(frames)
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return n


def read_all(frames, idle, cut, table, state):
    states, out = reader(table), []
    for f in frames:
        got = read(f, idle, cut, states, state)
        if got is None:
            return None
        out.append(got)
    return out


def cuts(common, most):
    """The places where the fields may begin, the last one first."""
    return range(common, max(7 if common > 7 else 0, common - most), -1)


def rotated(table, state):
    """The table with this state as state 0."""
    order = [state] + [s for s in range(len(table)) if s != state]
    return [[[c, order.index(after)] for c, after in table[s]] for s in order]


def with_table(frames, idle, common, code):
    """Tries one code at every cut. The first that reads all frames."""
    table = code['table']
    longest = max(len(c) for row in table for c, _ in row)
    for cut in cuts(common, longest + 1):
        states = [int(frames[0][cut - 1])] if code.get('level') else range(len(table))
        for state in states:
            got = read_all(frames, idle, cut, table, state)
            if got:
                new = code if code.get('level') else dict(code, table=rotated(table, state))
                return Line(new, cut, got)


def pulse_codes(frames, idle, common):
    """Two lengths of a mark, each with a pause after it."""
    for high in '10':
        pairs = {}
        for f in frames:
            place = f.find(flip(high) + high, common) + 1       # the first whole mark
            if not place:
                continue
            runs = f[place:].replace('01', '0 1').replace('10', '1 0').split()
            for a, b in zip(runs[::2], runs[1::2]):
                pairs[len(a), len(b)] = pairs.get((len(a), len(b)), 0) + 1
        for (a, b), (c, d) in ([sorted(pairs)] if len(pairs) == 2 else []):
            if a != c and max(a, b, c, d) <= 8:
                low = flip(high)
                yield dict(name='pulse', bits=1, table=[[[high * a + low * b, 0], [high * c + low * d, 0]]])


def fixed_codes():
    """Manchester, both kinds of biphase, and Miller, one of each. The other way to name
    the two bits comes later."""
    yield dict(name='manchester', bits=1, table=[[['01', 0], ['10', 0]]])
    for middle in (0, 1):
        rows = []
        for level in (0, 1):
            row = []
            for v in (0, 1):
                a = level ^ (v if middle else 1)
                b = a ^ (1 if middle else v)
                row.append(['%d%d' % (a, b), b])
            rows.append(row)
        yield dict(name='biphase', bits=1, level=True, table=rows)
    rows = []                       # Miller: the state is the level, + 2 after a 0
    for s in range(4):
        level, zero = s & 1, s >> 1
        a = level ^ zero
        rows.append([['%d%d' % (a, a), a + 2], ['%d%d' % (level, 1 - level), 1 - level]])
    yield dict(name='miller', bits=1, table=rows)


def destuffed(bits, least, stuff, last):
    """Takes the stuffed bits out. None if one of them is missing. last: the bit before
    the first one. Also how many were found."""
    n, kinds = stuff['n'], {'both': '01', 'ones': '1', 'zeros': '0'}[stuff['kind']]
    out, run, due, count, certain = [], 1, False, 0, None
    for i, b in enumerate(bits):
        if i == least:
            certain = len(out)
        if due:
            if b == last:
                if i < least:
                    return None
                break
            due, last, run = False, b, 1
            count += i < least
            continue
        out.append(b)
        run = run + 1 if b == last else 1
        last = b
        due = run == n and b in kinds
    return ''.join(out), len(out) if certain is None else certain, count


NRZ = dict(name='nrz', bits=1, table=[[['0', 0], ['1', 0]]])
NRZI = dict(name='nrzi', bits=1, level=True, table=[[['0', 0], ['1', 1]], [['1', 1], ['0', 0]]])


def stuffed(frames, idle, common):
    """NRZ and NRZI with stuffing: every reading without a contradiction, the one that
    saw the most stuffed bits first."""
    found = []
    for code in (NRZ, NRZI):
        for cut in cuts(common, 24) if common > 7 else ():
            level = int(frames[0][cut - 1])
            raw = read_all(frames, idle, cut, code['table'], level if code.get('level') else 0)
            before = frames[0][cut - 2:cut]
            last = before[1] if code is NRZ else '01'[before[0] != before[1]]
            earlier = frames[0][cut - 2] if code is NRZ else '01'[frames[0][cut - 3] != frames[0][cut - 2]]
            safe = last != earlier      # then the count is 1 wherever the head ends
            for kind in ('both',) if code is NRZ else ('both', 'zeros'):
                for n in range(3, 8):
                    stuff, got, seen = dict(n=n, kind=kind), [], 0
                    for bits, least in raw:
                        one = destuffed(bits, least, stuff, last)
                        if one is None:
                            break
                        got.append(one[:2])
                        seen += one[2]
                    else:
                        found.append((seen, safe, cut, n, kind, code, got))
    found.sort(key=lambda f: f[:3], reverse=True)
    done = set()
    for seen, safe, cut, n, kind, code, got in found:
        key = code['name'], n, kind
        # One safe cut is enough: the others give the same bits with more of the head.
        # An unsafe one matters only if the head ends inside the last run
        if safe and key in done or not seen:
            continue
        if not safe and len(set((frames[0] if code is NRZ else edges(frames[0]))[cut - 1:common])) > 1:
            continue
        if safe:
            done.add(key)
        line = Line(code, cut, got, dict(n=n, kind=kind), seen)
        line.risk = 0 if safe else 15   # bits: a tie goes to the safe one
        yield line


def swapped(line):
    """The same line with 0 and 1 named the other way round."""
    code = dict(line.code, table=[row[::-1] for row in line.code['table']])
    stuff = line.stuff and dict(line.stuff, kind=dict(both='both', ones='zeros', zeros='ones')[line.stuff['kind']])
    new = Line(code, line.cut, [], stuff, line.seen)
    new.bits, new.least = [flip(b) for b in line.bits], line.least
    return new


def renamed(line, orders):
    """The same line with other names for its symbols. orders: for each state, which of
    its symbols gets the value 0, 1 and so on."""
    old = line.code['table']
    table = [[row[v] for v in order] for row, order in zip(old, orders)]
    k = line.code['bits']
    names = [{v: format(i, '0%db' % k) for i, v in enumerate(order)} for order in orders]
    new = Line(dict(line.code, table=table), line.cut, [], line.stuff, line.seen)
    new.least = line.least
    for bits in line.bits:
        state, out = 0, []
        for i in range(0, len(bits), k):
            v = int(bits[i:i + k], 2)
            out.append(names[state][v])
            state = old[state][v][1]
        new.bits.append(''.join(out))
    return new


def namings(line):
    """Every way to name the symbols of a line. The wire does not tell which is right, but
    the length and the check do."""
    name, k = line.code['name'], line.code['bits']
    if name == 'miller':
        yield line
    elif name == 'machine':
        for turns in itertools.product((0, 1), repeat=len(line.code['table'])):
            yield renamed(line, [(1, 0) if t else (0, 1) for t in turns])
    elif k == 1:
        yield line
        yield swapped(line)
    elif k == 2:
        for order in itertools.permutations(range(4)):
            yield renamed(line, [order])
    elif k == 3:
        for order in triples(line):
            yield renamed(line, [order])


def triples(line):
    """The names of eight symbols that make some CRC divide the difference of any two frames of one
    length. Changing the same bits in all names does not change a difference, so
    7! names are tried, not 8!. Without a CRC nothing tells the names apart."""
    words = [[int(b[i:i + 3], 2) for i in range(0, n, 3)] for b, n in zip(line.bits, line.least)]
    groups = {}
    for w in words:
        groups.setdefault(len(w), []).append(w)
    pairs = sorted(((g[0], w) for g in groups.values() for w in g[1:] if w != g[0]), key=lambda p: len(p[0]))
    if len(pairs) < 5:
        return
    size = min(map(len, words))
    tail = next((n for n in range(size) if len({w[-1 - n] for w in words}) > 1), size)
    if tail > 5:
        return
    pairs = [p for p in pairs if len(p[0]) > 6 + tail][:9]
    if len(pairs) < 5:
        return
    size = len(pairs[0][0])
    firsts = [0] + [n for n in range(1, min(17, size - tail - 6)) if any(a[n - 1] != b[n - 1] for a, b in pairs)]
    for first in firsts:
        # where[pair][symbol]: a 1 at the lowest bit of each place that has it in one of the two
        where = [[sum(1 << 3 * i for i, (x, y) in enumerate(zip(a[first:][::-1], b[first:][::-1]))
                      if (x == s) != (y == s)) for s in range(8)] for a, b in pairs]
        tries = [(None, 'msb')] + [(w, 'lsb') for w in range(6, min(32, 3 * (size - tail - first) - 3) + 1, 3)]
        good = []
        for order in itertools.permutations(range(1, 8)):
            names = (0,) + order
            same = []
            for row in where:
                d = 0
                for bit in range(3):
                    x = 0
                    for s in range(1, 8):
                        if names[s] >> bit & 1:
                            x ^= row[s]
                    d ^= x << bit
                same.append(d)
            if any(checks.crc_polys(same, w, o, 3 * tail) for w, o in tries):
                good.append(names)
        if 0 < len(good) <= 48:
            for names in good:
                for turn in range(8):
                    yield tuple(sorted(range(8), key=lambda s: names[s] ^ turn))
            return


# ------------------------------------------------------------ codes that nobody knows

def chunks(frames, idle, cut, n):
    """The frames as words of n chips, and how many of them are certain."""
    out = []
    for f in frames:
        f = f[cut:]
        f += str(idle) * (-len(f) % n)
        out.append([f[i:i + n] for i in range(0, len(f), n)])
    return out


def machine(frames, most):
    """The smallest state machine that says these words, with at most two of them in each
    state, or None. The next state of a word is a guess, until the words after it
    contradict."""
    for size in range(1, most + 1):
        moves = [{} for _ in range(size)]
        trail, used = [], 1         # (frame, place, state, word, guess, used before)
        i = j = state = 0
        steps = 0
        while i < len(frames):
            if j == len(frames[i]):
                i, j, state = i + 1, 0, 0
                continue
            word, row = frames[i][j], moves[state]
            if word in row:
                state, j = row[word], j + 1
                continue
            if len(row) < 2:
                trail.append((i, j, state, word, 0, used))
                row[word] = 0
                state, j = 0, j + 1
                continue
            while trail:                            # back to the last guess
                i, j, state, word, guess, used = trail.pop()
                del moves[state][word]
                if guess + 1 < min(size, used + 1):
                    guess += 1
                    trail.append((i, j, state, word, guess, used))
                    moves[state][word] = guess
                    used = max(used, guess + 1)
                    state, j = guess, j + 1
                    break
            else:
                break
            steps += 1
            if steps > 200000:
                return None
        else:
            return moves
    return None


def spare(words, n):
    """A word that is not among these, for a symbol that nobody ever sent."""
    return next(w for w in (format(v, '0%db' % n) for v in range(1 << n)) if w not in words)


def machines(frames, idle, common):
    """Random state machines: 2 or 3 chips for a bit."""
    for n in (2, 3):
        for cut in cuts(common, n):
            moves = machine(chunks(frames, idle, cut, n), 4)
            if moves:
                table = []
                for row in moves:
                    row = dict(row)
                    while len(row) < 2:
                        row[spare(row, n)] = 0
                    table.append([[w, after] for w, after in sorted(row.items())])
                got = read_all(frames, idle, cut, table, 0)
                if got:
                    yield Line(dict(name='machine', bits=1, table=table), cut, got)


def blocks(frames, idle, common):
    """Random books of words: k bits as n chips."""
    for k in (2, 3, 4):
        for n in (k + 1, k + 2):
            for cut in cuts(common, n):
                book = {w for f in chunks(frames, idle, cut, n) for w in f}
                if len(book) > 1 << k or len(book) <= 1 << k - 1:
                    continue
                while len(book) < 1 << k:
                    book.add(spare(book, n))
                table = [[[w, 0] for w in sorted(book)]]
                got = read_all(frames, idle, cut, table, 0)
                if got:
                    yield Line(dict(name='%db%db' % (k, n), bits=k, table=table), cut, got)
