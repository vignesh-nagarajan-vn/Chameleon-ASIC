"""Does the picture blink at a rate that can hurt? Counts flashes in the single pictures of film.cjs.

    python3 scripts/livedie/flash.py FOLDER

WCAG 2.3.1 allows three flashes in any second. A flash is a pair of opposite changes of the relative luminance of
10% or more of its maximum, where the darker one is under 0.80, over an area of 341 x 256 CSS pixels or more
(a quarter of 10 degrees of view). This takes the mean of the luminance over windows a quarter of that size, so
it is stricter, and prints the worst second. It also reports the same for a change of 5%."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

RATE, SCALE = 30, 1.5                                     # as in film.cjs
WIDE, HIGH = int(341 / 2 * SCALE), int(256 / 2 * SCALE)


def luminance(path):
    c = np.asarray(Image.open(path).convert('RGB'), dtype=np.float32) / 255
    c = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    return c @ np.array([.2126, .7152, .0722], dtype=np.float32)


def windows(path):
    lum = luminance(path)
    s = np.pad(lum, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    ys, xs = np.arange(0, lum.shape[0] - HIGH + 1, HIGH // 3), np.arange(0, lum.shape[1] - WIDE + 1, WIDE // 3)
    y, x = np.meshgrid(ys, xs, indexing='ij')
    return ((s[y + HIGH, x + WIDE] - s[y, x + WIDE] - s[y + HIGH, x] + s[y, x]) / (WIDE * HIGH)).ravel()


def turns(series, least):
    """The pictures at which a change of at least `least` against the last turn is complete, with alternating signs."""
    out, low, high, way = [], series[0], series[0], 0
    for k, v in enumerate(series):
        low, high = min(low, v), max(high, v)
        if way <= 0 and v - low >= least and low < .8:
            out.append(k); way, high = 1, v
            low = v
        elif way >= 0 and high - v >= least and v < .8:
            out.append(k); way, low = -1, v
            high = v
    return out


def worst(rows, least):
    most = 0
    for series in rows.T:
        at = turns(series, least)
        most = max([most, *(sum(a <= b < a + RATE for b in at) for a in at)])
    return most / 2                                       # two opposite changes are one flash


if __name__ == '__main__':
    rows = np.array([windows(p) for p in sorted(Path(sys.argv[1]).glob('*.png'))])
    assert worst(np.tile([[0.], [.3]], (40, 3)), .1) >= 14, 'a picture that blinks 15 times a second is not noticed'
    print(f'{len(rows)} pictures, mean luminance of a window {rows.min():.3f} to {rows.max():.3f}')
    for least in (.1, .05):
        print(f'worst second at {least:.0%}: {worst(rows, least):g} flashes, three are allowed')
    sys.exit(worst(rows, .1) > 3)
