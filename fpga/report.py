#!/usr/bin/env python3
"""Reads fpga/build/seed*-60.json (nextpnr's reports) and prints the size, the speed of each
seed and the slowest path of the middle one: python3 fpga/report.py [--out FILE]"""
import glob
import json
import os
import re
import statistics
import sys

BUILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'build')
seeds = {}
for name in glob.glob(BUILD + '/seed*-60.json'):
    with open(name, encoding='utf-8') as f:
        report = json.load(f)
    [clock] = report['fmax']                                    # the chip's clock is the only one
    path = next(c for c in report['critical_paths'] if c['from'].endswith(clock) and c['to'].endswith(clock))['path']
    seeds[int(re.search(r'seed(\d+)-', name)[1])] = dict(
        mhz=round(report['fmax'][clock]['achieved'], 1), tables=sum(e['type'] == 'logic' for e in path),
        wire_ns=round(sum(e['delay'] for e in path if e['type'] == 'routing'), 1),
        total_ns=round(sum(e['delay'] for e in path), 1))
used = report['utilization']
speeds = [s['mhz'] for s in seeds.values()]
result = dict(lookup_tables=used['TRELLIS_COMB']['used'], of_lookup_tables=used['TRELLIS_COMB']['available'],
              flip_flops=used['TRELLIS_FF']['used'], block_rams=used['DP16KD']['used'],
              lowest=min(speeds), median=round(statistics.median(speeds), 1), highest=max(speeds),
              seeds=dict(sorted(seeds.items())))
print('| Seed | MHz | Lookup tables in the slowest path | Of its ns, in wires |\n|---|---|---|---|')
for n, s in result['seeds'].items():
    print(f"| {n} | {s['mhz']} | {s['tables']} | {s['wire_ns']} of {s['total_ns']} |")
print(f"\n{len(seeds)} seeds: {result['lowest']} to {result['highest']} MHz, median {result['median']}. "
      f"{result['lookup_tables']} of {result['of_lookup_tables']} lookup tables, {result['flip_flops']} flip-flops, "
      f"{result['block_rams']} block RAMs.")
if '--out' in sys.argv:
    with open(sys.argv[sys.argv.index('--out') + 1], 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=1)
