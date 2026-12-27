"""A longer look at a new chip: random programs on all four engines and both lanes at once.

SEEDS has a seed and a checksum for each block. The seed makes four programs, their data, and a
setting for every register. All engines run at once, then the host reads everything back: the
registers of the engines, their queues, the memory, the crossbar and the pins. Only blocks whose
answers do not depend on the speed of the host are in the list (board/gates/choose.py).
"""
import gc
from binascii import crc32

SEEDS = ((7, 0xa088ec4c), (14, 0x65fd67a5), (17, 0xf01adb5e), (20, 0xc3ee6a55), (24, 0x0b01a057),
         (28, 0x6beb7d4e), (34, 0x8527d29e), (39, 0xb25b2fde), (84, 0xd6d75990), (91, 0x572ce811),
         (110, 0x0bbaf98c), (118, 0x43c4f57f), (125, 0x81360012), (127, 0xb7f274d8), (134, 0x013797c9),
         (136, 0x37aef2f8), (145, 0xa126e28c), (153, 0x3b6cbb61), (176, 0x47e66ffe), (196, 0x50332348),
         (197, 0xa9f98fbf), (198, 0xf6813b0a), (199, 0xaa8b5599), (218, 0x669eaaef), (222, 0x16fb8e5c),
         (226, 0x163af955), (228, 0xce28777b), (230, 0x6704e3fe), (239, 0xc15d759c), (248, 0x04e1c819),
         (253, 0xc0e66cce), (271, 0xc0ee10ac), (281, 0xf2a1f535), (282, 0x0d31ebe4), (286, 0xb7fbd71d),
         (300, 0x7875403e), (312, 0x423d396f), (313, 0xcf1d6c09), (329, 0xe6782192), (336, 0x439f3ebe),
         (340, 0x8763acdb), (346, 0x9f6e059c), (363, 0x0b474b31), (370, 0xe19c0f37), (376, 0xbc768252),
         (382, 0xef4a0a55), (396, 0xa162c92f), (415, 0xf843f34b), (432, 0x7e828396), (445, 0x95a5101c),
         (446, 0x57d657e7), (458, 0x963c0ab7), (461, 0x701fcb7d), (462, 0x38cb8ac1))

OPS = b'\x00\x01\x02\x03\x04\x04\x05\x05\x06\x06\x06\x07\x07\x07\x08\x08\x08\x09\x0a\x0a\x0b\x0b\x0c\x0d\x0d\x0e\x0e\x10\x11\x12\x13\x14\x15\x16\x17'
CODE, WORDS, ROUTES = 16, 80, 6         # words of one program, of a block in the memory, settings of the crossbar


def numbers(seed):
    """xorshift, 32 bits"""
    r = seed * 0x9E3779B1 & 0xFFFFFFFF
    while True:
        r ^= r << 13 & 0xFFFFFFFF
        r ^= r >> 17
        r ^= r << 5 & 0xFFFFFFFF
        yield r


def instruction(r, pc, base):
    op, a = OPS[(r >> 18) % len(OPS)], r & 0x3FFFF
    if op in (1, 2):                    # jump and call: forward, on any condition there is
        a = (a >> 13) % 22 << 13 | a & 0x1C00 | pc + 1 + (a & 7)
    elif op == 3:
        a = (a >> 13) % 22 << 13 | a & 0x1C00
    elif op == 4:                       # a wait ends by its timeout, mostly
        a = a & 0x10FFF | (a >> 12 & 15) % 6 << 12 | (0x20000 if a & 7 else 0)
    elif op == 6 and a >> 15 == 6:
        a &= 0x1FFFF                    # not "out pc"
    elif op == 8:
        dst = (a >> 14) % 9
        a = (dst if dst != 6 else 2) << 14 | (a >> 10 & 15) % 9 << 10 | (a >> 8 & 3) % 3 << 8
    elif op == 11:
        a = (a >> 15) % 6 << 15 | a & 0x7FFF
    elif op == 12:
        a = (a >> 16) % 3 << 16 | a & 255
    elif op in (13, 14):
        a = (a >> 15) % 5 << 15 | (0x2000 if a & 0x300 == 0 else 0) | a & 0x1000 | base + a % WORDS
    delay = r >> 27 & 3 if r >> 5 & 7 else r >> 9 & 31
    return op << 27 | delay << 22 | (r >> 29 & 1) << 21 | (r >> 24 & 7) << 18 | a


def anything(n, pc, base):
    return [instruction(next(n), pc + i, base) for i in range(CODE)]


def alone(n, pc, base):
    """Anything, but no lane: those belong to the other engines"""
    code = anything(n, pc, base)
    for i in range(CODE):
        while code[i] >> 27 == 11 or code[i] >> 27 == 6 and code[i] >> 15 & 7 == 5 or code[i] >> 27 == 7 and code[i] >> 15 & 7 == 4:
            code[i] = instruction(next(n), pc + i, base)
    return code


def stores(n, pc, base):
    """After every instruction one that stores a register"""
    code = alone(n, pc, base)
    for i in range(0, CODE, 2):
        code[i + 1] = 14 << 27 | next(n) % 6 << 15 | pc + i
    return code


def queues(n, pc, base):
    """Moves two words from the host back to the host"""
    code = stores(n, pc, base)
    code[:6] = [w | (next(n) % 3 << 8 if w >> 27 == 8 else 0) for w in (0x48020000, 0x40011400, 0x50020000) * 2]
    return code


def calls(n, pc, base):
    """A call in a call, and back. On the way, sums that depend on the way."""
    code = alone(n, pc, base)
    for i in (0, 2):
        code[i] = 2 << 27 | pc + i + 2
        code[i + 1] = 16 + next(n) % 5 << 27 | next(n) & 0x2FFFF
    code[4] = 3 << 27
    return code


def through(n, pc, base, which):
    """Random bits go out through a lane, whose own receiver takes them back in"""
    r, bits = next(n), 0
    mode = 0x20F | r & 0xF0 | (0xC00 if r & 0x100 else 0)
    code = [11 << 27 | which, 13 << 27 | 3 << 15 | base + r % WORDS, 11 << 27 | 1 << 15 | mode,
            11 << 27 | 2 << 15 | 3 | r >> 7 & 4, 11 << 27 | 5 << 15]
    for i in range(6):
        r = next(n)
        k = r >> 8 & 15
        if k < 8 or i == 5:
            bits += 1 + (r & 15)
            code.append(6 << 27 | 5 << 15 | 1 + (r & 15))
        else:                           # a CRC reset, the CRC itself, the line held, another mode
            code.append(11 << 27 | (2 << 15 | r & 7 if k < 11 else 3 << 15 if k == 11 else 4 << 15 | r & 3 if k < 14
                                    else 1 << 15 | mode ^ (16 if k == 14 else r & 0x1C)))
    take = min(32, bits + 1 >> 1)       # some codes lose the first bits
    return code + [7 << 27 | 4 << 15 | take & 31, 14 << 27 | 4 << 15 | pc, 7 << 27 | 5 << 15,
                   8 << 27 | 2 << 14 | 8 << 10, 0]


def routes(n):
    """Where the 14 output pins come from: mostly an engine or a lane. A pin of uio never comes
    from a pin of uio: it could hold itself, and remember how it got there."""
    def source(most):
        r = next(n)
        return r >> 8 & 31 if r & 3 else 32 + (r >> 8) % most
    return [(0x1100, [source(24) | next(n) & 0x20000 for _ in range(6)]),
            (0x1108, [source(13) | source(13) << 8 | next(n) & 0x30000 for _ in range(8)])]


def block(seed):
    """Rounds. For each: what to write, [(address, words)], the levels of ui_in[4:0] one after
    the other (+ 256: with the pull-up resistors on uio instead of the pull-downs), and what
    to read at the end, [(address, count)]. The second round runs the same programs on what
    the first left behind. The last ones only connect the pins to something else."""
    n = numbers(seed)
    base = next(n) % (1024 - WORDS)
    kinds = [anything] * 4
    if next(n) % 8:
        kinds = [through, through, (queues, calls, stores)[next(n) % 3], (queues, calls, alone)[next(n) % 3]]
        k = next(n) & 3
        kinds = kinds[k:] + kinds[:k]
    code, which = [], next(n) & 1
    for e in range(4):
        if kinds[e] is through:
            code += through(n, base + CODE * e, base, which)
            which ^= 1
        else:
            code += kinds[e](n, base + CODE * e, base)
        code[-1] = 0xF0000000
    code += [next(n) for _ in range(WORDS - 4 * CODE)]
    out = [(base, code)]
    for e in range(4):
        at = 0x1000 + 64 * e
        first = base + CODE * e
        out.append((at, [first, first + CODE - 1 << 16 | first, 256 + next(n) % 700, next(n) & 0x773FFF]))
        out.append((at + 0x20, [next(n), next(n)]))
    out += routes(n)
    out.append((0x1110, [next(n) for _ in range(5)]))
    out.append((0x1118, [next(n) & 0x7FFF, next(n) & 0xFFFFFF]))
    for lane in range(2):
        config = [512 + next(n) % 1500] + [next(n) for _ in range(12)]
        few = next(n)
        for init, residue in ((2, 4), (9, 11)):         # the CRC_OK of a CRC that was just reset
            config[residue] = config[init] ^ (1 << (few >> 8 & 31) if few & 4 else 0)
        if few & 1:                     # a lane that finds its mark soon
            config[5] &= 0x03FFFF
            config[6] &= 0x000F000F
        if few & 2:                     # and stuffs often
            config[5] = config[5] & ~0xC00 | 0x100
        out.append((0x1200 + 128 * lane, config))
    out.append((0x1402, [next(n) & 255]))
    out.append((0x1404, [next(n) & 15]))
    engines = [(0x1000 + 64 * e + a, c) for e in range(4) for a, c in ((0x10, 8), (0x22, 1), (0x21, 1), (0x21, 1))]
    shared = [(base, WORDS), (0x1401, 1), (0x1405, 1), (0x1407, 1)]
    start = [(0x1008 + 64 * e, [1]) for e in range(4)]
    again = [(0x1402, [next(n) & 255]), (0x1403, [next(n) & 255]), (0x1110, [next(n) for _ in range(5)])]
    for e in range(4):
        again += [(0x1020 + 64 * e, [next(n), next(n)]), (0x1008 + 64 * e, [1 | next(n) & 24])]
    settings = [(0x1100, 26), (0x1404, 1)] + [(0x1000 + 64 * e, 4) for e in range(4)]
    rounds = [(out + start, [next(n) & 0x11F for _ in range(4)], engines + shared + settings),
              (again, [next(n) & 0x11F for _ in range(2)], engines + shared)]
    for _ in range(ROUTES):
        ui = next(n) & 31
        rounds.append((routes(n), [ui, ui + 256], []))
    return rounds


def play(tt, seed):
    """One block on a chip that was just reset. Returns the checksum of all answers."""
    from time import sleep_us
    pins = tt.pins
    select, clock, out, back = pins.pin_ui_in7, pins.pin_ui_in6, pins.pin_ui_in5, pins.pin_uo_out7
    total, word = 0, bytearray(4)

    def send(word, bits):
        for i in range(bits - 1, -1, -1):
            out.value(word >> i & 1)
            clock.value(1)
            clock.value(0)

    pads = [getattr(pins, 'pin_uio%d' % k) for k in range(8)]

    def levels(level):
        tt.ui_in.value = level & 255 | 128
        for pad in pads:
            pad.init(pull=pad.PULL_UP if level & 256 else pad.PULL_DOWN)
        sleep_us(300)
        return crc32(bytes((int(tt.uo_out.value) & 127, int(tt.uio_out.value))), total)

    tt.reset_project(True)
    tt.ui_in.value = 128
    for pad in pads:
        pad.init(pull=pad.PULL_DOWN)
    tt.reset_project(False)
    for writes, inputs, reads in block(seed):
        for address, words in writes:
            select.value(0)
            send(1 << 16 | address, 24)
            for w in words:
                send(w >> 16, 16)
                send(w & 65535, 16)
            select.value(1)
        for ui in inputs:
            total = levels(ui)
        for address, count in reads:
            select.value(0)
            send(2 << 16 | address, 24)
            send(0, 8)
            for _ in range(count):
                for i in range(4):
                    b = 0
                    for _ in range(8):
                        b = b << 1 | back.value()
                        clock.value(1)
                        clock.value(0)
                    word[i] = b
                total = crc32(word, total)
            select.value(1)
    gc.collect()
    return total & 0xFFFFFFFF


def run(tt, seeds=None):
    seeds = seeds or SEEDS
    bad = [seed for seed, right in seeds if play(tt, seed) != right]
    print('%d of %d blocks PASS' % (len(seeds) - len(bad), len(seeds)))
    if bad:
        print('FAIL', bad)
    return not bad


if 'tt' in globals():                   # pasted into the board after the reset, as the self-test is
    print(run(tt))
