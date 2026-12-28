"""Bits to fields: how long the frames are, what the bits around a unit are, where the
payload is, and which check fits.

Everything before the first bit that ever changes belongs to the head. A check that
covers a constant start of the frame then only has another start value.
"""
import itertools

from . import checks

MOST_USER, MOST_CHECK, MOST_TAIL = 12, 32, 8        # the widths that the family has


class Layout:
    """total: the bits of each frame. unit: bits of one payload unit, None if every
    frame is as long as the next. window: (first bit, bits, order) of the length field,
    count: its value in each frame. Only with bits around the units: units, the borders
    of the fields before the payload; start, tail and check, known places."""

    def __init__(self, bits, total, unit=None, window=None, count=None, **known):
        self.bits = [b[:t] for b, t in zip(bits, total)]
        self.total, self.unit, self.window, self.count = total, unit, window, count
        self.units = self.start = self.check = self.tail = None
        self.riddle = False         # a CRC divides all differences, and no more is known
        self.__dict__.update(known)
        # A bit of a random value is the same in all frames once in 2 ** (frames - 1)
        # times. A stretch that short says nothing if there are many places for it
        size, self.fixed = min(total), set()
        # a quarter of the frames may be all zeros or all ones
        random, place = len(bits) * 3 // 4 - 1, 0
        while place < size:
            end = place
            while end < size and constant(self.bits, end):
                end += 1
            if end > place and size * .5 ** (random * (end - place)) < .02 or place == 0:
                self.fixed.update(range(place, end))
            place = end + 1

    def still(self, place):
        return place in self.fixed


class Answer:
    """Fields and whitening as in sheet.py. check: its type. evidence: how many bits
    of the recording speak for it. behind: how many bits follow the payload."""

    def __init__(self, fields, whiten=None, check=None, evidence=0, behind=0):
        self.fields, self.whiten, self.check, self.evidence = fields, whiten, check, evidence
        self.behind, self.wrap, self.skip = behind, None, 0


def number(bits, order):
    return int(bits if order == 'msb' else bits[::-1], 2)


def lengths(bits, least, k, wrapped=False):
    """The ways to explain how long the frames are, the likely one first. A frame may
    be longer than what is certain, because the end can look like the idle line."""
    out, frames, most_unit = [], len(bits), 20 if wrapped else 16
    longest = max(least)
    loss = sum(longest - n for n in least)
    if all(len(b) >= longest for b in bits) and loss <= 3 * frames:
        out.append((loss, 0, Layout(bits, [longest] * frames)))
    lo, hi = least.index(min(least)), least.index(longest)
    spread, seen = longest - min(least), set()
    room = min(least)
    if spread >= 3:
        for first in range(0, min(room, 70), k):
            for width in range(k, 13, k):
                if first + width > room:
                    break
                for order in ('msb', 'lsb') if width > 1 else ('msb',):
                    step = number(bits[hi][first:first + width], order) - number(bits[lo][first:first + width], order)
                    if step <= 0 or spread + 14 < 4 * step or spread - 14 > most_unit * step:
                        continue
                    high = first if order == 'msb' else first + width - k
                    if width > k and all(constant(bits, p) for p in range(high, high + k)) and '1' not in bits[0][high:high + k]:
                        continue                    # the narrower window says the same
                    count = [number(b[first:first + width], order) for b in bits]
                    if min(count) < 1:
                        continue
                    for unit in range(max(4, (spread - 14) // step), min(most_unit, (spread + 14) // step) + 1):
                        if unit % k:
                            continue
                        rest = max(n - unit * c for n, c in zip(least, count))
                        total = [unit * c + rest for c in count]
                        loss = sum(total) - sum(least)
                        if loss > 3 * frames or any(t > len(b) for t, b in zip(total, bits)):
                            continue
                        key = unit, tuple(count)
                        if key not in seen:
                            seen.add(key)
                            if wrapped or not told_by_length(bits, total, first, width):
                                out.append((loss, unit, Layout(bits, total, unit, (first, width, order), count)))
    best = min((o[0] for o in out), default=0)
    out.sort(key=lambda o: (o[0] > 1.5 * best + 12, -o[1]))
    return [o[2] for o in out[:40]]


def told_by_length(bits, total, first, width):
    """Do bits near the length field change with the length and only with it? Then they
    belong to it."""
    for place in range(max(0, first - 12), min(first + width + 12, min(total))):
        if not first <= place < first + width and not constant(bits, place):
            if len({(t, b[place]) for t, b in zip(total, bits)}) == len(set(total)):
                return True
    return False


def constant(bits, place):
    return len({b[place] for b in bits}) == 1


def constant_end(layout):
    n = 0
    while n < min(layout.total) and len({b[-1 - n] for b in layout.bits}) == 1:
        n += 1
    return n


# ------------------------------------------------------------ whitening

def masks(payloads):
    """Whitening that the frames show by themselves. Traffic has payloads of nothing
    but zeros or ones, and then the wire carries the LFSR. Returns a list of
    candidates, best first. None stands for no whitening."""
    ranked = []
    for i, z in enumerate(payloads):
        score = 0
        for j, y in enumerate(payloads):
            if i != j and len(y) <= len(z):
                part = z[:len(y)]
                if y == part or all(a != b for a, b in zip(y, part)):
                    score += len(y) - 1
        size, _ = checks.shortest_lfsr(z)
        if size <= 17:
            score += max(0, len(z) - 2 * size - 4)
        ranked.append((score, z))
    ranked.sort(reverse=True)
    score, z = ranked[0]
    if score < 12:
        return [None]
    if len(set(z)) == 1:                            # zeros on the wire: nothing whitens
        return [None]
    out = []
    for stream in (z, z.translate(str.maketrans('01', '10'))):
        w = checks.whitener(stream)
        if w:
            out.append(w)
    out.sort(key=lambda w: w['width'])
    return out + [None]


def white(whiten, n):
    from ..protogen import wire
    return wire.white(whiten, n)


def xor(a, b):
    return format(int(a, 2) ^ int(b, 2), '0%db' % len(a)) if a else ''


# ------------------------------------------------------------ the fields around it

def variable_runs(layout, first, last, k):
    """[first, last) of every stretch before the payload that changes from frame to
    frame, without the length field."""
    out = []
    window = layout.window or (0, 0, '')
    for place in range(first, last, k):
        inside = window[0] <= place < window[0] + window[1]
        if inside or all(layout.still(p) for p in range(place, place + k)):
            continue
        if out and out[-1][1] == place:
            out[-1][1] = place + k
        else:
            out.append([place, place + k])
    return out


def split_run(run, k):
    """The ways to see one or two host values in a stretch of changing bits."""
    a, b = run
    orders = lambda n: ('msb', 'lsb') if n > 1 else ('msb',)
    one = [[(a, b, o)] for o in orders(b - a)] if b - a <= MOST_USER else []
    two = [[(a, c, o), (c, b, p)] for c in range(a + k, b, k) if c - a <= MOST_USER and b - c <= MOST_USER
           for o in orders(c - a) for p in orders(b - c)]
    return one, two


def users(layout, last, k):
    """The ways to cut the changing bits before the payload into host values: at most
    two, as in the family."""
    if layout.units is not None:                    # the borders are known
        runs = [(a, b) for a, b in layout.units if b <= last and not (layout.window and a <= layout.window[0] < b)
                and any(not layout.still(p) for p in range(a, b))]
        ways = [[]]
        for a, b in runs:
            ways = [w + [(a, b, o)] for w in ways for o in (('msb', 'lsb') if b - a > 1 else ('msb',))]
        return ways if len(runs) <= 3 else []
    runs = variable_runs(layout, 0, last, k)
    if not runs:
        return [[]]
    if len(runs) == 1:
        one, two = split_run(runs[0], k)
        return one + two
    if len(runs) == 2:
        return [a + b for a in split_run(runs[0], k)[0] for b in split_run(runs[1], k)[0]]
    return []


def before_payload(layout, start, k, known=()):
    """The fields in front of the payload, and the bit where each begins. known: host
    values with their borders and orders, from a sum."""
    out, places, b = [], [], layout.bits
    marks = {a: ('user', e, o) for a, e, o in known}
    if layout.window:
        a, n, o = layout.window
        low, high = a // k * k, -(-(a + n) // k) * k
        if layout.units is not None:
            low, high = next(u for u in layout.units if u[0] <= a < u[1])
        marks[low] = 'length', high, o
    borders = sorted({a for a, _ in layout.units or ()} | set(marks) | {start})
    place = 0
    while place < start:
        if place in marks:
            kind, end, order = marks[place]
            f = dict(type=kind, bits=end - place, order=order)
            if kind == 'length':
                f['add'] = None
        else:
            limit = min(x for x in borders if x > place)
            if layout.units is not None:
                end = limit
                still = all(layout.still(p) for p in range(place, end))
            else:
                still, end = None, place
                while end < limit and end - place + k <= 16:
                    same = all(layout.still(p) for p in range(end, end + k))
                    if still not in (None, same):
                        break
                    still, end = same, end + k
            f = dict(type='const' if still else 'user', bits=end - place, order='msb')
            if still:
                f['value'] = int(b[0][place:end], 2)
        out.append(f)
        places.append(place)
        place = end
    return out, places


def assemble(layout, k, start, unit, order, tail, check=None, covers=None, whiten=None, known=(), evidence=0):
    """The answer. check: its field without 'start'. covers: the first bit under it."""
    size = check['bits'] if check else 0
    if layout.unit:
        many = [(t - tail - size - start) // unit for t in layout.total]
        if any((t - tail - size - start) % unit for t in layout.total) or min(many) < 1:
            return None
        add = layout.count[0] - many[0]
        if add < 0:
            return None
    else:
        many = [(layout.total[0] - tail - size - start) // unit]
    if covers and covers < start and covers not in before_payload(layout, start, k, known)[1]:
        first, a = before_payload(layout, covers, k, known)
        rest_, z = [], []
        place = covers
        while place < start:
            end = min(start, place + 16 - 16 % k)
            rest_.append(dict(type='user', bits=end - place, order='msb'))
            z.append(place)
            place = end
        fields, places = first + rest_, a + z
    else:
        fields, places = before_payload(layout, start, k, known)
    for f in fields:
        if f['type'] == 'length':
            f['add'] = add
    fields.append(dict(type='payload', bits=unit, order=order, max=max(many), fixed=not layout.unit))
    places.append(start)
    if check:
        covers = covers or 0
        if covers and covers not in places:
            return None
        fields.append(dict(check, start=places.index(covers) if covers else 0))
    if tail:
        for i in range(0, tail, 16 - 16 % k):
            part = layout.bits[0][layout.total[0] - tail:][i:i + 16 - 16 % k]
            fields.append(dict(type='const', bits=len(part), order='msb', value=int(part, 2)))
    return Answer(fields, whiten, check and check['type'], evidence, size + tail)


def units_for(layout, first, end, k):
    """Frames of one length: (start, unit) of a payload that fills the last stretch of
    changing bits, in as few units as possible."""
    if layout.start is not None:
        return layout.start, layout.known_unit
    place = end
    while place > first and not all(layout.still(p) for p in range(place - k, place)):
        place -= k
    size = end - place
    if size <= 0:
        return None
    ways = []
    for unit in range(k, 17, k):
        many = size // unit
        left = size - many * unit
        if many and many * unit <= 512:
            ways.append((many + 2 * (left > 0) + (left > 16), -unit, place + left, unit))
    return min(ways)[2:] if ways else None


# ------------------------------------------------------------ the checks

def starts(layout, k, last):
    """The bits where a check may begin: 0, or right after a bit that changes."""
    if layout.units is not None:
        inside = [a for a, _ in layout.units[1:]] + [layout.start]
        if not layout.unit:
            inside += range(layout.start + layout.known_unit, last, layout.known_unit)
        return [0] + [p for p in inside if p < last]
    found = [p for p in range(k, last, k) if any(not layout.still(q) for q in range(p - k, p))]
    if layout.window:
        a, w, _ = layout.window
        found = sorted({a + w if a < p < a + w else p for p in found})
    return [0] + found


def crc(layout, k):
    """All CRCs that the differences of frames of one length allow."""
    groups = {}
    for i, t in enumerate(layout.total):
        groups.setdefault(t, []).append(i)
    pairs = [(t, int(layout.bits[g[0]], 2) ^ int(layout.bits[i], 2)) for t, g in groups.items() for i in g[1:]]
    pairs = [p for p in pairs if p[1]]
    pairs.sort(key=lambda p: -p[0])
    if len(pairs) < 5:
        return
    end = layout.tail if layout.tail is not None else constant_end(layout)
    if end > 16 or end % k:
        return
    shortest = min(layout.total) - end
    last = min(shortest - 4, 48)
    plain, small, odd = [], [], []
    for first in starts(layout, k, last):
        same = [d & (1 << t - first) - 1 for t, d in pairs]
        tries = [('msb', layout.check)]
        widths = [layout.check] if layout.check else range(4 + -4 % k, min(MOST_CHECK, shortest - first - 1) + 1, k)
        tries += [('lsb', w) for w in widths]
        for order, width in tries:
            for n, g in enumerate(checks.crc_polys(same, width, order, end)):
                size = g.bit_length() - 1
                if size % k or size + end + first >= min(layout.total) or size > 16 and layout.units is not None:
                    continue
                before = {b[t - end - size - 1] for b, t in zip(layout.bits, layout.total)}
                if len(before) == 1:                # the payload does not end there
                    continue
                (small if n else plain).append((first, order, g, size))
    # A final XOR of zeros or ones is the usual one. So it decides between two ideas
    for ideas in (plain, small):
        for first, order, g, size in ideas:
            answer = crc_rest(layout, k, first, order, g, size, end)
            if answer:
                answer.evidence = (len(pairs) - 1) * size
                out = next(f['xorout'] for f in answer.fields if f['type'] == 'crc')
                if out in (0, (1 << size) - 1) or not layout.unit:
                    yield answer
                else:
                    odd.append(answer)
        yield from odd
        odd = []
    if any(size > 12 for _, _, _, size in plain):
        layout.riddle = True


def crc_rest(layout, k, first, order, g, size, end):
    """The start value, the final XOR and the whitening of a CRC."""
    n = len(layout.bits)
    data = [b[:t - end - size] for b, t in zip(layout.bits, layout.total)]
    have = [number(b[t - end - size:t - end], order) for b, t in zip(layout.bits, layout.total)]

    def samples(whiten, start):
        out = []
        for d, h in zip(data, have):
            if whiten:
                d = d[:start] + xor(d[start:], white(whiten, len(d) - start))
            d = d[first:]
            out.append((len(d), checks.rest(int(d, 2) << size, g) ^ h))
        return out

    def field(found):
        return dict(type='crc', bits=size, order=order, poly=g ^ 1 << size, init=found[0], xorout=found[1])

    if not layout.unit:
        found = checks.start_and_end(samples(None, 0), size, g)
        place = units_for(layout, first, layout.total[0] - end - size, k)
        if found and place:
            return assemble(layout, k, place[0], place[1], 'msb', end, field(found), first)
        return None
    a, w, _ = layout.window
    base = layout.total[0] - end - size - layout.unit * layout.count[0]
    places = [base + layout.unit * add for add in range(min(layout.count) - 1, -1, -1)][-12:]
    if layout.start is not None:
        places = [layout.start]
    places = [s for s in places if s >= a + w and s % k == 0 and s >= first and
              (not first or all(layout.still(p) for p in range(first, s)) or (s - first) % layout.unit == 0)]
    for whitened in (True, False):
        for start in places:
            cand = masks([d[start:] for d in data])
            for whiten in cand:
                if bool(whiten) != whitened:
                    continue
                if not whiten and cand[0] and len({len(d) for d in data}) < 3:
                    continue
                found = checks.start_and_end(samples(whiten, start), size, g)
                if found:
                    answer = assemble(layout, k, start, layout.unit, 'msb', end, field(found), first, whiten)
                    if answer:
                        return answer
    return None


def column(values):
    return sum(v << i for i, v in enumerate(values))


def sums(layout, k, whitened=False):
    """Sums and XORs of the values. The lowest bit of both is the parity of the lowest
    bits of the values, which sorts out nearly every wrong idea."""
    frames, n = layout.bits, len(layout.bits)
    full = (1 << n) - 1
    ints = [int(b, 2) for b in frames]
    end = min(constant_end(layout), MOST_TAIL)
    tails = [layout.tail] if layout.tail is not None else range(0, end + 1, k)
    sizes = [layout.check] if layout.check else range(6 + -6 % k, 17, k)
    ways, runs, mask_cache = {}, None, {}
    # The widest first: a part of a check is a check too
    for size in sorted(sizes, reverse=True):
        for tail in tails:
            ends = [t - tail - size for t in layout.total]
            if min(ends) < 4 or len({b[e:e + size] for b, e in zip(frames, ends)}) == 1:
                continue                            # what is always the same checks nothing
            for start, unit in payload_places(layout, k, ends):
                if min(ends) - start < unit:
                    continue
                if start not in ways:
                    ways[start] = []
                    for way in users(layout, start, k):
                        values = [[number(b[a:e], o) for a, e, o in way] for b in frames]
                        if layout.unit:
                            values = [v + [c] for v, c in zip(values, layout.count)]
                        ways[start].append((column(sum(v) & 1 for v in values), way, values))
                choices = [None]
                if whitened:
                    key = start, tail + size
                    if key not in mask_cache:
                        mask_cache[key] = [m for m in masks([b[start:e] for b, e in zip(frames, ends)]) if m]
                    choices = mask_cache[key]
                for whiten in choices:
                    if whiten:
                        noise = white(whiten, max(ends) - start)
                        pay = [int(b[start:e], 2) ^ int(noise[:e - start], 2) for b, e in zip(frames, ends)]
                    else:
                        pay = [(v >> tail + size) & (1 << e - start) - 1 for v, e in zip(ints, ends)]
                    comb = sum(1 << j for j in range(0, max(ends) - start, unit))
                    for order in ('msb', 'lsb'):
                        teeth = comb if order == 'msb' else comb << unit - 1
                        mine = column((v & teeth).bit_count() & 1 for v in pay)
                        for turn in ('msb', 'lsb'):
                            low = tail if turn == 'msb' else tail + size - 1
                            want = mine ^ column(v >> low & 1 for v in ints)
                            cases = [(None, 0, (), [[0]] * n)] if want in (0, full) else []
                            cases += [(0, c, way, values) for c, way, values in ways[start]
                                      if want ^ c in (0, full) and (way or layout.unit or start == 0)]
                            for covers, _, way, values in cases:
                                got = sum_rest(layout, k, start, unit, order, turn, tail, size, ends, pay,
                                               covers, way, values, whiten)
                                if got:
                                    yield got


def payload_places(layout, k, ends):
    """(first bit, unit) of every payload that is possible."""
    if layout.start is not None:
        return [(layout.start, layout.unit or layout.known_unit)]
    if layout.unit:
        a, w, _ = layout.window
        base = ends[0] - layout.unit * layout.count[0]
        return [(base + layout.unit * add, layout.unit) for add in range(4, -1, -1)
                if base + layout.unit * add >= a + w and add < min(layout.count) and (base + layout.unit * add) % k == 0]
    first = ends[0]
    while first > 0 and any(not layout.still(p) for p in range(first - k, first)):
        first -= k
    return [(s, unit) for unit in range(4 + -4 % k, 17, k) for s in range(first, min(first + 25, ends[0]), k)
            if (ends[0] - s) % unit == 0 and ends[0] - s <= 32 * unit]


def sum_rest(layout, k, start, unit, order, turn, tail, size, ends, pay, covers, way, values, whiten):
    top = (1 << unit) - 1
    totals = {'sum': [], 'xor': []}
    for i, v in enumerate(pay):
        plus, both = sum(values[i]), 0
        for x in values[i]:
            both ^= x
        for _ in range((ends[i] - start) // unit):
            x = v & top
            if order == 'lsb':
                x = checks.flip(x, unit)
            plus, both, v = plus + x, both ^ x, v >> unit
        totals['sum'].append(plus)
        totals['xor'].append(both)
    have = [number(b[e:e + size], turn) for b, e in zip(layout.bits, ends)]
    for kind in ('xor', 'sum'):
        found = checks.total(kind, totals[kind], have, size)
        if found:
            field = dict(type=kind, bits=size, order=turn, init=found[0], xorout=found[1])
            # The length and constants in front count too. They are in the start value,
            # as far as they are always the same
            answer = assemble(layout, k, start, unit, order, tail, field, start if covers is None else 0, whiten,
                              way, (len(pay) - 1) * min(size, 8))
            if answer:
                return constants_out(answer, covers)
    return None


def constants_out(answer, covers):
    """The start value was found without the constants. The sheet has them as fields
    under the check, so they are taken out of the start value."""
    check = next(f for f in answer.fields if f['type'] in ('sum', 'xor'))
    for f in answer.fields[:answer.fields.index(check)]:
        if f['type'] == 'const' and covers is not None:
            v = check['init']
            check['init'] = (v - f['value'] if check['type'] == 'sum' else v ^ f['value']) & (1 << check['bits']) - 1
    return answer


def nothing(layout, k):
    """No check: only the borders of the payload."""
    end = layout.tail if layout.tail is not None else constant_end(layout)
    end -= end % k
    if layout.check:
        return None
    if not layout.unit:
        place = units_for(layout, 0, layout.total[0] - end, k)
        return place and assemble(layout, k, place[0], place[1], 'msb', end)
    a, w, _ = layout.window
    if layout.start is not None:
        return assemble(layout, k, layout.start, layout.unit, 'msb', end)
    for tail in range(end, -1, -k):
        base = layout.total[0] - tail - layout.unit * layout.count[0]
        for add in range(min(layout.count) - 1, -1, -1):
            start = base + layout.unit * add
            if start >= a + w and start % k == 0:
                return assemble(layout, k, start, layout.unit, 'msb', tail)
    return None


# ------------------------------------------------------------ bits around units

def wraps(nrz):
    for before in ('0', '1') if nrz else ('', '0', '1'):
        flat = '10'[int(before or 0)]
        for after in (flat, flat * 2) if nrz else ('', '0', '1', '00', '01', '10', '11'):
            for parity in (None, 'even', 'odd'):
                if before or after or parity:
                    yield dict(before=before, after=after, parity=parity)


def fits(bits, place, width, wrap):
    """Is there a unit with this many data bits at this place?"""
    b, a = wrap['before'], wrap['after']
    if not bits.startswith(b, place):
        return False
    place += len(b)
    end = place + width + (wrap['parity'] is not None)
    if len(bits) < end + len(a) or not bits.startswith(a, end):
        return False
    return not wrap['parity'] or bits.count('1', place, end) % 2 == (wrap['parity'] == 'odd')


def unwrapped(bits, least, nrz):
    """Layouts of frames with start, stop or parity bits, taken out. Yields (wrap,
    bits before the first field, layout, evidence)."""
    room = 8 if nrz else 16
    sizes = lengths(bits, least, 1, True)
    for wrap in wraps(nrz):
        over = len(wrap['before'] + wrap['after']) + (wrap['parity'] is not None)
        most = min(room, 16 - over)
        for size in sizes:
            for more in range(4 if nrz else 2):
                total = [t + more for t in size.total]
                if any(t > len(b) for t, b in zip(total, bits)):
                    continue
                yield from wrapped_layouts(bits, total, size, wrap, over, most)


def wrapped_layouts(bits, total, size, wrap, over, most):
    frames = range(len(bits))

    def good(places, width):
        return all(fits(bits[i], places[i], width, wrap) for i in frames)

    def still(places, width):
        a = places[0]
        return len({bits[i][places[i]:places[i] + width] for i in frames}) == 1

    cut = lambda b, place, width: b[place + len(wrap['before']):place + len(wrap['before']) + width]
    tails = [None]
    for t in range(1, 9):
        places = [x - t - over for x in total]
        if t <= most and min(places) >= 0 and good(places, t) and still(places, t + over):
            tails.append(t)
    for tail in tails:
        end = [x - (tail + over if tail else 0) for x in total]
        sizes = [c for c in range(4, most + 1) if min(end) > c + over and good([e - c - over for e in end], c)]
        for check in sizes + [None]:
            stop = [e - (check + over if check else 0) for e in end]
            for start, unit in wrapped_payload(bits, stop, size, over, most, good, wrap):
                many = [(s - start) // (unit + over) for s in stop]
                for before in itertools.islice(front(bits, start, wrap, over, most, size.window), 16):
                    first = before[0][0] if before else start
                    clean, units, place = [], [], 0
                    for a, w in before:
                        units.append((place, place + w))
                        place += w
                    for i in frames:
                        b = bits[i]
                        text = ''.join(cut(b, a, w) for a, w in before)
                        text += ''.join(cut(b, start + j * (unit + over), unit) for j in range(many[i]))
                        if check:
                            text += cut(b, stop[i], check)
                        if tail:
                            text += cut(b, end[i], tail)
                        clean.append(text)
                    window, count = None, None
                    if size.unit:
                        a, w, o = size.window
                        j = next((j for j, (p, d) in enumerate(before) if p + len(wrap['before']) <= a and
                                  a + w <= p + len(wrap['before']) + d), None)
                        if j is None:
                            continue
                        window = units[j][0], units[j][1] - units[j][0], o
                        count = [number(c[units[j][0]:units[j][1]], o) for c in clean]
                        if len({x - y for x, y in zip(count, size.count)}) != 1:
                            continue
                    layout = Layout(clean, [len(c) for c in clean], unit if size.unit else None, window, count,
                                    units=units, start=place, check=check or 0, tail=tail or 0, known_unit=unit)
                    changing = sum(any(not constant(clean, q) for q in range(*u)) for u in units) + bool(check)
                    yield wrap, first, layout, (sum(many) + changing * len(bits)) * over


def wrapped_payload(bits, stop, size, over, most, good, wrap):
    frames = range(len(bits))
    if size.unit:
        unit = size.unit - over
        if not 4 <= unit <= most:
            return
        base = stop[0] - size.unit * size.count[0]
        for add in range(5):
            start = base + size.unit * add
            many = [c - add for c in size.count]
            if start >= size.window[0] + size.window[1] and min(many) >= 1 and all(
                    fits(bits[i], start + j * size.unit, unit, wrap) for i in frames for j in range(many[i])):
                yield start, unit
        return
    for unit in range(4, most + 1):
        many, place = 0, stop[0]
        while many < 32 and place >= unit + over:
            place -= unit + over
            if not good([place] * len(bits), unit) or all(constant(bits, p) for p in range(place, place + unit + over)):
                break
            many += 1
        for n in range(many, max(0, many - 3), -1):
            yield stop[0] - n * (unit + over), unit


def front(bits, start, wrap, over, most, window):
    """The units before the payload, from the last one back to the first bit that
    changes. Yields the ways with at most three units that differ in more than how they
    cut the constants. The fewest units come first."""
    todo, told = [(start, [])], []
    while todo:
        place, units = todo.pop(0)
        if all(constant(bits, p) for p in range(place)):
            key = tuple(u for u in units if not all(constant(bits, p) for p in range(u[0], u[0] + u[1] + over)))
            if told.count(key) < 3:
                told.append(key)
                yield units
            continue
        if len(units) == 3:
            continue
        for width in range(1, min(12, most) + 1):
            a = place - width - over
            if a < 0 or not all(fits(b, a, width, wrap) for b in bits):
                continue
            data = a + len(wrap['before'])
            length = window and data <= window[0] < data + width
            # A value of the host changes in all its bits
            if length or len({constant(bits, q) for q in range(data, data + width)}) == 1:
                todo.append((a, [(a, width)] + units))
