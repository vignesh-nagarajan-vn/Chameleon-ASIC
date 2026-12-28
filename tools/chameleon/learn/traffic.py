"""The other side: a sender that knows the data sheet, and the exam. The learner gets
only what record() returns."""
import random

from ..protogen import bench, sheet as sheets, wire

CLOCK, TICK = 60e6, 4
HEARD = 24                          # frames in the recording, in pairs
PAUSE = 450000                      # clocks between two pairs, for the host to read 1,000 words


def talk(sheet, frames, rng, pause=PAUSE, flips=()):
    """Edges [(clock, level)] of a sender with this sheet: pairs as close together as
    the sheet allows, then a pause. Its clock is off by up to 0.5 %, each edge by up to 5 % of
    a chip. flips: {number: (unit, bit)} damages a payload bit."""
    idle, chip = sheet['idle'], CLOCK / sheet['chip_rate'] * (1 + rng.uniform(-bench.SKEW, bench.SKEW))
    level, edges, time = idle, [(0, idle)], 40 * chip + rng.random()
    flips = dict(flips)
    for number, (user, payload) in enumerate(frames):
        chips = wire.send(sheet, user, payload, flips.get(number))
        for i, c in enumerate(chips + str(idle)):
            if int(c) != level:
                level = int(c)
                edges.append((round(time + (i + rng.uniform(-bench.SHIFT, bench.SHIFT)) * chip), level))
        time += (len(chips) + sheet['gap']) * chip + (pause if number % 2 else 0)
    return edges


def traffic(sheet, seed, values=bench.values):
    """The frames to be heard and their edges."""
    rng = random.Random('%s/heard' % seed)
    frames = [values(sheet, rng) for _ in range(HEARD)]
    return frames, talk(sheet, frames, rng)


def recorded(edges, frames=2, most=1000):
    """What record.cham would keep of the edges, without the chip: the first tick at or
    after each edge."""
    takes, level = [], edges[0][1]
    stamps, start = [], 0
    for clock, _ in edges[1:]:
        if stamps and clock - stamps[-1] > PAUSE:
            takes.append((start, level, stamps[:most], len(stamps) > most))
            start, stamps = stamps[-1] + PAUSE // 2, []
        stamps.append(-(-clock // TICK) * TICK)
    takes.append((start, level, stamps[:most], len(stamps) > most))
    return takes


# ------------------------------------------------------------ the exam

SAID, FRESH = 4, 8                  # new frames of the chip, fresh frames of the inventor


def news(sheet, heard, rng):
    """Four messages to say, by the learned sheet alone. The host wants payloads that it
    has not heard. It does not know where the inventor's payload begins, only where it
    ends, so it takes messages whose last bits are new. And it keeps to lengths that it has
    heard."""
    p = sheets.payload(sheet)
    text = lambda pay: ''.join(wire.wire_order(v, p['bits'], p['order']) for v in pay)
    idle = str(sheet['idle'])
    payloads = [wire.receive(sheet, idle * 20 + f + idle * 400)[1] for f in heard]
    old, sizes = {text(p) for p in payloads}, sorted({len(p) for p in payloads})
    out = []
    for _ in range(SAID):
        best = None
        for _ in range(40):
            n = rng.choice(sizes)
            user = [rng.randrange(1 << f['bits']) for f in sheet['fields'] if f['type'] == 'user']
            pay = [rng.randrange(1 << p['bits']) for _ in range(n)]
            t = text(pay)
            size = next((k for k in range(1, len(t) + 1) if all(o[-k:] != t[-k:] for o in old)), 999)
            if best is None or size < best[0]:
                best = size, user, pay
        out.append(best[1:])
        old.add(text(best[2]))
    return out


def fresh(sheet, seed, values=bench.values):
    """Eight frames that the learner never heard, every second one with a damaged payload
    bit: (frames, flips, edges, chips)."""
    rng = random.Random('%s/fresh' % seed)
    frames = [values(sheet, rng) for _ in range(FRESH)]
    flips = {n: (rng.randrange(len(frames[n][1])), rng.randrange(sheets.payload(sheet)['bits']))
             for n in range(0, FRESH, 2)}
    return frames, flips, talk(sheet, frames, rng, bench.PAUSE, flips)


def reading(sheet, chips):
    """What a receiver of this sheet makes of a frame: its values, or None."""
    idle = str(sheet['idle'])
    try:
        return wire.receive(sheet, idle * 20 + chips + idle * 400)[:2]
    except wire.Bad:
        return None


def judge_said(sheet, chips, heard):
    """None, or what the inventor's receiver has against a frame."""
    got = reading(sheet, chips)
    if got is None:
        return 'the inventor refuses a frame'
    return 'the payload is not new' if got[1] in [p for _, p in heard] else None


def judge_heard(truth, mine):
    """truth, mine: a value or None for each frame. The same frames have to be accepted,
    and equal messages have to be equal, different ones different."""
    if [t is None for t in truth] != [m is None for m in mine]:
        return 'accepts %d frames, the inventor %d' % (sum(m is not None for m in mine),
                                                       sum(t is not None for t in truth))
    pairs = [(repr(t), repr(m)) for t, m in zip(truth, mine) if t is not None]
    if not len({t for t, _ in pairs}) == len({m for _, m in pairs}) == len(set(pairs)):
        return 'equal messages do not have equal values'
    return None
