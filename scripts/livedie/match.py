"""Finds which register bit of the RTL each flip-flop of the netlist is, by its values in the same recordings."""
import collections


def signature(changes, start, names):
    """{name: (first value, clocks at which it changes)}"""
    at = {n: [] for n in names}
    for clock in sorted(changes):
        for n in changes[clock]:
            if n in at:
                at[n].append(clock)
    return {n: (start.get(n, 'x'), tuple(at[n])) for n in names}


def match(runs, flops, bits):
    """runs: [((netlist changes, start), (RTL changes, start)), ...]. Returns {flop: [(bit, inverted), ...]}, all
    bits with the same values in every clock of every run. A flop that never moves is left out."""
    left, right = collections.defaultdict(list), collections.defaultdict(list)
    for chip, rtl in runs:
        for n, s in signature(*chip, flops).items():
            left[n].append(s)
        for n, s in signature(*rtl, bits).items():
            right[n].append(s)
    index = collections.defaultdict(list)
    for n, s in right.items():
        index[tuple(s)].append(n)
    turn = {'0': '1', '1': '0'}
    out = {}
    for n, s in left.items():
        if any(clocks for _, clocks in s):
            same = index.get(tuple(s), [])
            other = index.get(tuple((turn.get(v, v), c) for v, c in s), [])
            out[n] = [(b, False) for b in same] + [(b, True) for b in other]
    return out
