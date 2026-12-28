"""The arithmetic behind a check: polynomials over two values as Python integers, the
highest bit first on the wire."""


def gcd(a, b):
    while b:
        n = b.bit_length()
        while a.bit_length() >= n:
            a ^= b << a.bit_length() - n
        a, b = b, a
    return a


def rest(a, g):
    n = g.bit_length()
    while a.bit_length() >= n:
        a ^= g << a.bit_length() - n
    return a


def flip(value, width):
    return int(format(value, '0%db' % width)[::-1], 2) if width else 0


def solve(rows, unknowns):
    """rows: integers with one bit for each unknown and the right side in bit
    `unknowns`. Returns (one solution, the free directions) or None."""
    pivots = {}
    for row in rows:
        for p, r in pivots.items():
            if row >> p & 1:
                row ^= r
        low = row & (1 << unknowns) - 1
        if not low:
            if row:
                return None
            continue
        p = low.bit_length() - 1
        for q in pivots:
            if pivots[q] >> p & 1:
                pivots[q] ^= row
        pivots[p] = row
    one = sum((r >> unknowns & 1) << p for p, r in pivots.items())
    free = []
    for f in range(unknowns):
        if f not in pivots:
            free.append(1 << f | sum((r >> f & 1) << p for p, r in pivots.items()))
    return one, free


def start_and_end(samples, width, g):
    """samples: (bits under the check, CRC of them from start value 0, XORed with what
    the wire has). Finds a start value and a final XOR that explain all of them, or None.
    When several do, the final XOR is 0 or all ones if it can be."""
    rows, seen = [], {}
    for length, value in samples:
        if seen.setdefault(length, value) != value:
            return None
    for length, value in seen.items():
        power = [rest(1 << length + i, g) for i in range(width)]
        for b in range(width):
            row = 1 << width + b | (value >> b & 1) << 2 * width
            for i in range(width):
                row |= (power[i] >> b & 1) << i
            rows.append(row)
    ones = (1 << width) - 1
    for wish in (0, ones):
        found = solve(rows + [1 << width + b | (wish >> b & 1) << 2 * width for b in range(width)], 2 * width)
        if found:
            break
    else:
        found = solve(rows, 2 * width)
        if not found:
            return None
    return found[0] & ones, found[0] >> width


def quotient(a, b):
    """a / b if it is whole, or 0."""
    q = 0
    while a.bit_length() >= b.bit_length():
        n = a.bit_length() - b.bit_length()
        q |= 1 << n
        a ^= b << n
    return 0 if a else q


def crc_polys(same, width, order, tail, enough=5):
    """same: differences of frames of one length, as integers, with `tail` constant
    bits at the end. The polynomials they allow, with their highest term, the likely one
    first. width None: any, and only for the order 'msb'. A few differences can share a
    small factor by chance, so the result is also tried without one."""
    g, count = 0, 0
    for d in same:
        d >>= tail
        if width and order == 'lsb':
            d = d >> width << width | flip(d & (1 << width) - 1, width)
        if not d:
            continue
        g, count = gcd(d, g) if g else d, count + 1
        if g.bit_length() - 1 < (width or 4):
            return []
    if count < enough or not g & 1:
        return []
    found = [g] + [quotient(g, f) for f in (3, 5, 7, 9, 11, 13)]
    return [f for f in found if 5 <= f.bit_length() <= 33 and (not width or f.bit_length() == width + 1)]


def shortest_lfsr(bits):
    """Berlekamp and Massey: (length, connection polynomial with bit i for the bit i
    places back)."""
    c, b, l, m = 1, 1, 0, 1
    past = 0                        # bit i: the bit i places back
    for n, ch in enumerate(bits):
        past = past << 1 | (ch == '1')
        if (past & c).bit_count() & 1:
            t = c
            c ^= b << m
            if 2 * l <= n:
                l, b, m = n + 1 - l, t, 1
            else:
                m += 1
        else:
            m += 1
    return l, c


def whitener(bits):
    """The shortest LFSR of sheet.py that puts out these bits, or None if it would be
    longer than 16 bits."""
    shortest, c = shortest_lfsr(bits)
    if not 1 <= shortest <= 16:
        return None
    width = shortest
    while not c >> width & 1:       # its polynomial has to have a 1 at the end
        width += 1
        if width > 16:
            return None
        rows = [sum(int(bits[n - i]) << i - 1 for i in range(1, width + 1)) | int(bits[n]) << width
                for n in range(width, len(bits))]
        found = solve(rows + [1 << width - 1 | 1 << width], width)
        c = found[0] << 1 | 1 if found else 1
    # s[n] = sum of c_i s[n-i]. The register of wire.white() has the polynomial with
    # c_i at the bit width - i
    poly = sum((c >> i & 1) << width - i for i in range(1, width + 1))
    reg, seed = 0, 0                # its seed, bit by bit: the output is linear in it
    for i in range(width):
        out = reg >> width - 1 & 1
        want = int(bits[i]) if i < len(bits) else 0
        bit = out ^ want
        seed |= bit << width - 1 - i
        reg ^= bit << width - 1     # the seed bit as it arrives at the top
        reg = (reg << 1 ^ poly * (reg >> width - 1 & 1)) & (1 << width) - 1
    return dict(width=width, poly=poly, seed=seed)


def total(kind, values, checks, width):
    """The start value and the final XOR of a sum or an XOR, or None. values: what is
    summed up in each frame, checks: what the wire has."""
    top = (1 << width) - 1
    if kind == 'xor':
        found = {(v ^ q) & top for v, q in zip(values, checks)}
        return (found.pop(), 0) if len(found) == 1 else None
    for out in (0, top):
        found = {((q ^ out) - v) & top for v, q in zip(values, checks)}
        if len(found) == 1:
            return found.pop(), out
    # Bit by bit from the lowest. Each bit has two choices, and the next one shows
    # which of them was right
    todo = [(0, 0, 0)]
    while todo:
        j, init, out = todo.pop()
        if j == width:
            return init, out
        for bit in (1, 0):
            i = init | bit << j
            x = {(i + v ^ q) >> j & 1 for v, q in zip(values, checks)}
            if len(x) == 1:
                todo.append((j + 1, i, out | x.pop() << j))
    return None
