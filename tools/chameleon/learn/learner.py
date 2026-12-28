"""The search: from takes of the wire to a data sheet that reads every frame of them."""
import copy
import itertools

from . import GaveUp, fields, hear, lines
from ..protogen import compiler, sheet as sheets, wire


def early(line, frames, pick=0, most=24):
    """The bits that the line code reads right before the cut, as far as they go: they
    are constant and belong to the head. [(bits, place, state)], the last one first. When
    two symbols end alike, the bits of pick say which one to take, the first bit for the
    first such place."""
    code, out = line.code, []
    table, head = code['table'], frames[0][:line.cut]
    state = int(head[-1]) if code.get('level') else 0
    place = len(head)
    while len(out) < most:
        found = [(c, s, v) for s, row in enumerate(table) for v, (c, after) in enumerate(row)
                 if after == state and place > len(c) and head[place - len(c):place] == c and
                 (not code.get('level') or int(head[place - len(c) - 1]) == s)]
        if not found:
            break
        c, state, v = found[pick & 1 and len(found) - 1]
        if len(found) > 1:
            pick >>= 1
        place -= len(c)
        out.append((format(v, '0%db' % code['bits']), place, state))
    return out


def sheet_of(heard, line, answer, back, before):
    """The data sheet, or None if it breaks a rule. back: how many symbols of the
    constant start become a field instead of a part of the head."""
    cut, state = (line.cut, 0) if not back else before[back - 1][1:]
    code = dict(line.code)
    if not code.get('level') and state:
        code['table'] = lines.rotated(code['table'], state)
    parts = copy.deepcopy(answer.fields)
    k = code['bits']
    if back > answer.skip and answer.wrap is None:
        bits = ''.join(b for b, _, _ in reversed(before[answer.skip:back]))
        step, new = 16 - 16 % k, []
        for i in range(0, len(bits), step):
            piece = bits[i:i + step]
            new.append(dict(type='const', bits=len(piece), order='msb', value=int(piece, 2)))
        for f in parts:
            if 'start' in f:
                f['start'] += len(new)
        parts = new + parts
    head = heard.frames[0][:cut]
    base = dict(chip_rate=round(hear.CLOCK / heard.chip), idle=heard.idle, gap=heard.gap, head=head,
                code=code, stuff=line.stuff, wrap=answer.wrap, whiten=answer.whiten, fields=parts)
    for mark in range(16, 7, -1):
        s = dict(base, mark=mark)
        if len(head) + 20 < mark:
            continue
        try:
            sheets.check(s)
            return s
        except sheets.SheetError as e:
            if 'without an edge' in str(e):
                run = sheets.longest_run(s)
                if run is None or run > 24:
                    return None
                s['max_run'] = max([run] + [len(r) for r in head.replace('01', '0 1').replace('10', '1 0').split()])
                try:
                    sheets.check(s)
                    return s
                except sheets.SheetError:
                    pass
    return None


def reads(sheet, heard):
    """Does the sheet read every recorded frame?"""
    idle = str(heard.idle)
    try:
        for f in heard.frames:
            wire.receive(sheet, idle * 20 + f + idle * 400)
    except wire.Bad:
        return False
    return True


def more_front(answer, before):
    """The same answer with constant units in front as fields and not as a part of the
    head: the end of the head has to be a pattern that comes only once."""
    start = ''.join(b for b, _, _ in reversed(before))
    todo = [answer]
    while todo:
        a = todo.pop(0)
        yield a
        w, end = a.wrap, len(start) - a.skip
        over = len(w['before'] + w['after']) + (w['parity'] is not None)
        for width in range(1, min(12, 16 - over) + 1) if len(a.fields) < 8 else ():
            place = end - width - over
            if place >= 0 and fields.fits(start, place, width, w):
                b = copy.deepcopy(a)
                data = start[place + len(w['before']):][:width]
                b.fields.insert(0, dict(type='const', bits=width, order='msb', value=int(data, 2)))
                for f in b.fields:
                    if 'start' in f:
                        f['start'] += 1
                b.skip += width + over
                todo.append(b)


def finished(heard, line, answer, before):
    """The first sheet from this answer that obeys the rules, reads the recording and,
    if there is a choice, fits the chip."""
    good = None
    if len(answer.fields) > 8:              # more than any protocol of the family has
        return None
    places = [0] if line.stuff else range(answer.skip, len(before) + 1)
    ways = [(back, answer) for back in places]
    if answer.wrap:
        ways = [(a.skip, a) for a in more_front(answer, before)]
    for back, a in ways:
        s = sheet_of(heard, line, a, back, before)
        if s and reads(s, heard):
            good = good or s
            try:
                compiler.build(s)
                return s
            except compiler.DoesNotFit:
                if back > answer.skip + 6:
                    break
    return good


def wrapped(line, before, nrz):
    """Answers with bits around the units. The constant start belongs to it, because the
    first of those bits is constant."""
    start = ''.join(b for b, _, _ in reversed(before))
    bits = [start + b for b in line.bits]
    least = [n + len(start) for n in line.least]
    best = []
    for wrap, first, layout, seen in fields.unwrapped(bits, least, nrz):
        if seen >= 24 and first <= len(start):
            best.append((seen, len(start) - first, wrap, layout))
    best.sort(key=lambda b: -b[0])
    return best


def answers(line, before, riddles):
    """Every reading of the bits as fields, with a check or without. riddles: gets the
    layouts that seem to have a CRC and no answer with one."""
    k = line.code['bits']
    layouts = []
    if k == 1 and not line.stuff:
        found = wrapped(line, before, line.code['name'] == 'nrz')
        if found:
            top = found[0][0]
            layouts = [(w, skip, l) for seen, skip, w, l in found if seen > top * .5][:80]
    if line.code['name'] != 'nrz' or line.stuff:
        layouts += [(None, 0, l) for l in fields.lengths(line.bits, line.least, k)]
        # The highest bit of a length can be always 1, and then it is before the cut
        some = min(len(before), 12 // k)
        if some:
            start = ''.join(b for b, _, _ in reversed(before[:some]))
            longer = fields.lengths([start + b for b in line.bits], [n + len(start) for n in line.least], k)
            layouts += [(None, some, l) for l in longer if l.unit and l.window[0] < len(start)]
    for wrap, skip, layout in layouts:
        sums = [list(itertools.islice(fields.sums(layout, k, white), 24)) for white in (False, True)]
        # A window with only a part of a sum can fit too. The best leave the least to the payload
        sums = [sorted(found, key=lambda a: -a.behind) for found in sums]
        for found in (fields.crc(layout, k), *sums):
            for a in itertools.islice(found, 3):
                a.wrap, a.skip = wrap, skip
                yield a
        if layout.riddle:
            riddles.append(layout)
        a = fields.nothing(layout, k)
        if a:
            a.wrap, a.skip = wrap, skip
            yield a


def candidates(heard):
    """Groups of lines. A group is tried only if the ones before it say nothing."""
    common = lines.prefix(heard.frames)
    codes = itertools.chain(lines.fixed_codes(), lines.pulse_codes(heard.frames, heard.idle, common), [lines.NRZ])
    found = (lines.with_table(heard.frames, heard.idle, common, code) for code in codes)
    yield [line for line in found if line]
    books = list(lines.blocks(heard.frames, heard.idle, common))
    yield [*lines.machines(heard.frames, heard.idle, common), *(b for b in books if b.code['bits'] == 2)]
    yield [b for b in books if b.code['bits'] == 3]
    yield list(lines.stuffed(heard.frames, heard.idle, common))


def cost(sheet, heard):
    """How many bits it takes to say what was heard, with this sheet: the values that it
    leaves open in every frame, and the sheet itself. The shortest description wins."""
    idle, bits = str(heard.idle), 0
    p = sheets.payload(sheet)
    users = sum(f['bits'] for f in sheet['fields'] if f['type'] == 'user')
    for f in heard.frames:
        payload = wire.receive(sheet, idle * 20 + f + idle * 400)[1]
        bits += users + p['bits'] * len(payload) + 3 * (not p['fixed'])
    return bits + 10 * len(sheet['fields']) + 10 * bool(sheet['wrap'])


def checked(sheet):
    return any(f['type'] in sheets.CHECKS for f in sheet['fields'])


def nameless(heard):
    """How many bits the recording has as a book of 8 or 16 words, or None. Without a CRC
    nobody can tell which word means what."""
    books = [b for b in lines.blocks(heard.frames, heard.idle, lines.prefix(heard.frames)) if b.code['bits'] > 2]
    return min((sum(b.least) for b in books), default=None)


def learn(takes):
    """The data sheet behind the takes. Raises GaveUp."""
    for heard in hear.ways(takes):
        found, riddles = [], []
        for group in candidates(heard):
            for line in group:
                for named in lines.namings(line):
                    starts = []
                    for pick in range(1 if line.stuff else 4):
                        before = [] if line.stuff else early(named, heard.frames, pick)
                        if before not in starts:
                            starts.append(before)
                    for before in starts:
                        for answer in answers(named, before, riddles):
                            s = finished(heard, named, answer, before)
                            if s and (named.code['bits'] < 3 or checked(s)):
                                found.append((cost(s, heard) + line.risk, len(found), s))
            if found and checked(min(found)[2]):
                return min(found)[2]
        # Without a check there is less evidence, so every group had its turn
        book = nameless(heard)
        if riddles:
            raise GaveUp('a CRC that no start value explains')
        if found and (book is None or min(found)[0] < book):
            return min(found)[2]
        if book:
            raise GaveUp('a code with more than four words, and nothing tells what they mean')
    raise GaveUp('no line code and no fields that explain the recording')
