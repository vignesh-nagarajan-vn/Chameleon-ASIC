"""Edges to frames of chips.

A take is what the chip recorded between two looks of the host:
(start, level, stamps, full). start is the time when it began to listen, level the
line at that time, stamps the time of every edge after it, all in clocks. full says that
the memory ended before the frame did.
"""
from . import GaveUp

CLOCK = 60e6
QUIET = 15, 30                      # chips without an edge that end a frame, to be tried


def fit(runs, chip):
    """The chip time nearest to `chip` that explains the runs, and how many runs are far
    from a multiple of it. An edge may be 5 % of a chip early or late, and a stamp 4 clocks."""
    for _ in range(6):
        whole = [max(1, round(r / chip)) for r in runs]
        chip = sum(runs) / sum(whole)
    return chip, sum(abs(r / chip - max(1, round(r / chip))) > .15 + 4 / chip for r in runs)


def chip_time(takes):
    """The shortest time the line holds a level, from all runs and not from one."""
    runs = sorted(b - a for _, _, stamps, _ in takes for a, b in zip(stamps, stamps[1:]))
    if len(runs) < 50:
        raise GaveUp('hearing: too few edges')
    short = runs[5] * 1.15 + 4      # a stamp comes up to 4 clocks late
    group = [r for r in runs if r <= short]
    first = sum(group) / len(group)
    near = [r for r in runs if r < 10.5 * first]
    for part in (1, 2, 3):          # the shortest run may be 2 or 3 chips
        chip, far = fit(near, first / part)
        if far < 6 and .8 < chip * part / first < 1.25:
            return chip
    raise GaveUp('hearing: the runs are no multiples of one time')


class Heard:
    """chip: clocks. idle: level. gap: chips. frames: text of chips, from the first
    edge to the last one, so that chips at the idle level at the end are missing."""


def frames(takes, quiet=QUIET[0]):
    h = Heard()
    h.chip = chip_time(takes)
    h.frames, gaps, rests, whole = [], [], [0, 0], []
    for start, level, stamps, full in takes:
        parts, last = [], start             # (level before it, stamps), None: the end of a frame
        for i, t in enumerate(stamps):
            if t - last > quiet * h.chip:
                if parts:
                    gaps.append((t - last) / h.chip)
                rests[level ^ i & 1] += 1
                parts.append((level ^ i & 1, []))
            elif i == 0:
                parts.append((None, []))
            parts[-1][1].append(t)
            last = t
        whole += parts[:-1] if full else parts
    if min(rests) * 10 > sum(rests):
        raise GaveUp('hearing: no one idle level')
    h.idle = rests.index(max(rests))
    for before, part in whole:
        if before != h.idle or len(part) % 2:
            continue
        level, text = 1 - h.idle, ''
        for a, b in zip(part, part[1:]):
            text += str(level) * max(1, round((b - a) / h.chip))
            level = 1 - level
        h.frames.append(text)
    if len(h.frames) < 8:
        raise GaveUp('hearing: %d whole frames are too few' % len(h.frames))
    if len(set(h.frames)) < 4:
        raise GaveUp('hearing: %d different frames are too few' % len(set(h.frames)))
    h.gap = int(min(gaps, default=40) + .5)
    return h


def ways(takes):
    """The recording with each idea of how long a silence ends a frame. Raises GaveUp if none
    gives frames."""
    found, why = [], None
    for quiet in QUIET:
        try:
            found.append(frames(takes, quiet))
        except GaveUp as e:
            why = why or e
    if not found:
        raise why
    return found
