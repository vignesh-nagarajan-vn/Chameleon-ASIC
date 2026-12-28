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
    from a multiple of it."""
    for _ in range(6):
        whole = [max(1, round(r / chip)) for r in runs]
        chip = sum(runs) / sum(whole)
    return chip, sum(abs(r / chip - max(1, round(r / chip))) > .42 for r in runs)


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
    levels = {level for _, level, _, _ in takes}
    if len(levels) != 1:
        raise GaveUp('hearing: no one idle level')
    h.idle, h.chip = levels.pop(), chip_time(takes)
    h.frames, gaps = [], []
    for start, _, stamps, full in takes:
        parts, last = [[]], start
        for i, t in enumerate(stamps):
            if t - last > quiet * h.chip:
                if parts[-1]:
                    parts.append([])
                    gaps.append((t - last) / h.chip)
            elif i == 0:
                parts[0] = None     # it began in the middle of a frame
            if parts[-1] is not None:
                parts[-1].append(t)
            last = t
        if full:
            parts.pop()
        for part in parts:
            if not part or len(part) % 2:
                continue
            level, text = 1 - h.idle, ''
            for a, b in zip(part, part[1:]):
                text += str(level) * max(1, round((b - a) / h.chip))
                level = 1 - level
            h.frames.append(text)
    if len(h.frames) < 8:
        raise GaveUp('hearing: %d whole frames are too few' % len(h.frames))
    h.gap = int(min(gaps, default=40) + .5)
    return h
