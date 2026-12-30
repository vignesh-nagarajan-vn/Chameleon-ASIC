#!/usr/bin/env python3
"""Makes everything that the picture of the chip at work is drawn from, out of one run of the layout tools.

    make.py DATA [SCENE...]     playground/die/die.bin, names.bin and SCENE.bin, for all scenes or for some

DATA is a folder with layout.def, netlist.v and source.txt: the branch live-die-data, unpacked, or what fetch.sh
makes. Work goes there too, and what is already there is not made again. In order:

  1. names.py    asks the Hardcaml source which block made each register
  2. record.py   runs the tests of scenes.py on the RTL and records the pins. The sealed protocols have recordings
  3. replay.py   plays the pins into the netlist and into the RTL. The outputs have to be the recorded ones
  4. layout.py   reads the routes, blocks.py finds the block of each net
  5. pack.py     writes the files

It needs dune and Hardcaml, Icarus 13 (IVERILOG_BIN), test/requirements.txt, and about 20 minutes on four cores."""
import json
import os
import pickle
import subprocess
import sys
import urllib.request
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(HERE), str(ROOT / 'tools'), str(ROOT / 'playground')]
import blocks  # noqa: E402
import check  # noqa: E402
import layout  # noqa: E402
import match  # noqa: E402
import pack  # noqa: E402
import replay  # noqa: E402
import vcd  # noqa: E402
from chameleon import asm  # noqa: E402

OUT = ROOT / 'playground' / 'die'
LEF = replay.PDK + 'sg13cmos5l_stdcell/lef/sg13cmos5l_stdcell.lef'
# name: title, program, clocks of the recording (a gap is a pause that is cut), pins as (label, port, bit).
# Without a .txt from scenes.py, the recording is the one in playground/recordings.
SCENES = {
    'uart': ('UART', 'uart_tx/uart_tx', [(6220, 7540)], [('TX', 'uo', 4)]),
    'usb': ('USB, low speed', 'usb_ls/usb_ls_tx', [(15380, 17600)], [('D+', 'uo', 1), ('D-', 'uo', 0)]),
    'pd': ('USB Power Delivery', 'usb_power_delivery/usb_pd', [(139900, 148640)], [('CC', 'uio', 0)]),
    'break': ('I2C with a breakpoint', 'i2c_break/i2c_break', [(109900, 112500), (113600, 114400), (119660, 122280)],
              [('SCL in', 'uio', 2), ('SDA in', 'uio', 3), ('SCL out', 'uio', 0), ('SDA out', 'uio', 1)]),
    'mdio': ('MDIO', 'mdio/mdio_sta', [(30000, 33000)], [('MDC', 'uio', 0), ('MDIO', 'uio', 1)]),
    'i2s': ('I2S audio', 'i2s/i2s_controller', [(27000, 30000)], [('SCK', 'uo', 0), ('WS', 'uo', 1), ('SD', 'uo', 2)]),
    'sdcard_sd': ('SD card', 'sdcard_sd/sd_host', [(45300, 48300)], [('CLK', 'uo', 0), ('CMD', 'uio', 0)]),
    'aud': ('AUD branch trace', 'aud/aud_target', [(33000, 36000)],
            [('AUDCK', 'uo', 0), ('/SYNC', 'uo', 1), ('D0', 'uo', 2), ('D1', 'uo', 3), ('D2', 'uo', 4), ('D3', 'uo', 5)]),
    'ir_nec': ('Infrared, NEC', 'ir_nec/nec_tx', [(21000, 27000)], [('IR', 'uo', 0)]),
    'dali': ('DALI lighting', 'dali/dali_controller', [(48000, 54000)], [('TX', 'uo', 0), ('RX', 'ui', 0)]),
}


RUNNING = 1                                               # hw/src/engine.ml, state_running

EXTRA = 'registers'                                       # a run of scenes.py that is not shown


def level(row, port, bit):
    _, ui, uio, drive, oe, uo, _ = row
    if port == 'uio':
        return (drive if oe >> bit & 1 else uio) >> bit & 1
    return (ui if port == 'ui' else uo) >> bit & 1


def recording(data, name):
    mine = data / 'rec' / f'{name}.txt'
    return mine if mine.exists() else ROOT / 'playground' / 'recordings' / f'{name}.rec'


def changes(data, name):
    """[what switched in the netlist, in the RTL, and a hash of the first by check.py]"""
    keep = data / 'run' / f'{name}.pickle'
    spans = SCENES[name][2] if name in SCENES else [(100, len(replay.rows_of(recording(data, name))) - 8)]
    if keep.exists():
        have, *rest = pickle.loads(keep.read_bytes())
        if have == spans:
            return rest
    keep.parent.mkdir(exist_ok=True)
    out = []
    for which in ('netlist', 'rtl'):
        path = keep.with_name(f'{name}_{which}')
        print(name, which, replay.run(data, recording(data, name), spans[0][0] - 4, spans[-1][1] + 4, path, which), flush=True)
        out.append(vcd.switched(f'{path}.vcd', values=True))
        if which == 'netlist':
            digest = check.of_vcd(f'{path}.vcd', spans)
        Path(f'{path}.vcd').unlink()
    out.append(digest)
    keep.write_bytes(pickle.dumps((spans, *out)))
    return out


class Values:
    """The value of a register of the RTL at any clock of a run, from its changes."""

    def __init__(self, run, registers):
        self.changes, self.start = run
        self.of = {}
        for reg, (width, name) in registers.items():
            self.of.setdefault(name, (reg, width))

    def series(self, name, clocks):
        reg, width = self.of[name]
        bits = [reg if width == 1 else f'{reg}[{k}]' for k in range(width)]
        now = {b: self.start[b] for b in bits}
        at, out = min(self.changes), []
        for clock in clocks:
            while at <= clock:
                now.update((b, v) for b, v in self.changes.get(at, {}).items() if b in now)
                at += 1
            out.append(sum(int(now[b]) << k for k, b in enumerate(bits)))
        return out


def scene(name, rtl, registers, rows):
    """What the head of a scene says, and the changes of its pins."""
    title, program, spans, pins = SCENES[name]
    clocks = [k for a, b in spans for k in range(a, b)]
    if any((a - spans[0][0]) % 4 != 0 for a, _ in spans) or any((b - a) % 4 for a, b in spans):
        raise SystemExit(f'{name}: a pause has to be cut at whole turns of the four engines')
    values = Values(rtl, registers)
    turn = values.series('pipeline__Turn', clocks)
    if any((turn[0] + k) & 3 != t for k, t in enumerate(turn)):
        raise SystemExit(f'{name}: the turn of the engines is not what this file expects')
    state = [values.series(f'ring{p}__state', clocks) for p in range(4)]
    running = sorted({(turn[k] + p) & 3 for p in range(4) for k, s in enumerate(state[p]) if s == RUNNING})
    now = [[level(rows[k + 1], port, bit) for _, port, bit in pins] for k in clocks]
    before = [level(rows[clocks[0]], port, bit) for _, port, bit in pins]
    moves = {}
    for k, row in zip(clocks, now):
        hit = [i for i, v in enumerate(row) if v != before[i]]
        if hit:
            moves[k] = hit
        before = row
    cuts, at = [], 0
    for (a, b), (c, _) in zip(spans, spans[1:]):
        at += b - a
        cuts.append([at, c - b])
    words = len(asm.assemble_file(str(ROOT / 'programs' / f'{program}.cham'))[0].words)
    return clocks, moves, {
        'title': title, 'program': program, 'words': words, 'engines': running, 'slot': turn[0], 'from': clocks[0], 'cuts': cuts,
        'pins': [[label, f'{port}[{bit}]', level(rows[clocks[0]], port, bit)] for label, port, bit in pins]}


def main():
    data, names = Path(sys.argv[1]).resolve(), sys.argv[2:] or list(SCENES)
    if not (data / 'cells.lef').exists():
        version = next(line.split()[1] for line in (data / 'source.txt').read_text().splitlines() if line.startswith('pdk'))
        with urllib.request.urlopen(LEF.format(version)) as r:
            (data / 'cells.lef').write_bytes(r.read())
    if not (data / 'names.json').exists():
        subprocess.run([sys.executable, HERE / 'names.py', data / 'names.json'], check=True)
    if not (data / 'netlist.vvp').exists() or not (data / 'rtl.vvp').exists():
        replay.build(data)
    every = [*names, EXTRA]
    mine = [n for n in every if f'async def scene_{n}(' in (HERE / 'scenes.py').read_text() and not (data / 'rec' / f'{n}.txt').exists()]
    if mine:
        subprocess.run([sys.executable, HERE / 'record.py', data / 'rec', *mine], check=True, env={**os.environ, 'PYTHONPATH': str(ROOT / 'tools')})
    registers = json.loads((data / 'names.json').read_text())
    with ProcessPoolExecutor(int(os.environ.get('JOBS', os.cpu_count() or 1))) as pool:
        runs = dict(zip(every, pool.map(changes, [data] * len(every), every)))

    cells, chip = layout.lef(data / 'cells.lef'), layout.read(data / 'layout.def', data / 'cells.lef')
    flops = {n for n, v in chip['nets'].items() if 'dfrbpq' in chip['cells'].get(v['driver'][0], ('',))[0]}
    alias = {k: v for k, v in blocks.aliases(ROOT / 'src/chameleon.v').items() if registers.get(v[0], [0, ''])[1]}
    bits = {n for n in next(iter(runs.values()))[1][1] if blocks.split(n) in set(alias.values())}
    named = {n for n in flops if blocks.split(n) in alias}
    # The names have to be right: the values of a register are the same on both sides.
    same = match.match([r[:2] for r in runs.values()], flops, bits)
    wrong = [n for n in named & set(same) if alias[blocks.split(n)] not in [blocks.split(b) for b, _ in same[n]]]
    if wrong:
        raise SystemExit(f'{len(wrong)} registers do not do what their name says: {wrong[:5]}')
    found, unclear = {}, []
    for n in flops - named:
        places = {registers[blocks.split(b)[0]][1].split('__')[0] for b, _ in same.get(n, [])}
        if len(places) == 1:
            found[n] = blocks.split(same[n][0][0])
        else:
            unclear.append(n)
    block, what, _ = blocks.assign(chip, cells, registers, alias, found)
    count = Counter(block.values())
    print(f'{len(flops)} registers: {len(named)} by name, {len(found)} by value, {len(unclear)} unclear')
    print('nets by block:', dict(count.most_common()))

    # Nets that switch together get numbers next to each other. That makes the scenes small.
    when = {}
    for n in names:
        for clock, nets in runs[n][0][0].items():
            for net in nets:
                when.setdefault(net, []).append((names.index(n), clock))
    order = sorted((n for n in chip['nets'] if block[n] != 'clock'),
                   key=lambda n: (blocks.BLOCKS.index(block[n]), when.get(n, [])[:30], chip['nets'][n]['at']))
    OUT.mkdir(exist_ok=True)
    source = dict(line.split(None, 1) for line in (data / 'source.txt').read_text().splitlines() if ' ' in line)
    def middle(which):
        spots = [chip['nets'][n]['at'] for n in order if block[n] in which]
        return list(pack.on_grid(*(int(sorted(s[k] for s in spots)[len(spots) // 2]) for k in (0, 1))))
    x0, y0, x1, y1 = layout.SRAM_BOX
    places = {'memory': list(pack.on_grid((x0 + x1) // 2, (y0 + y1) // 2)), 'engine': middle(blocks.CORE)}
    places.update({b: middle({b}) for b in ('lane0', 'lane1', 'crossbar', 'host')})
    facts = {'places': places, 'clocks_left_out': count['clock'], 'unplaced': count['none'], 'sram': list(layout.SRAM_BOX), 'run': source.get('run', '')}
    print('die.bin', pack.die(OUT / 'die.bin', chip, order, block, list(blocks.BLOCKS), **facts))
    print('names.bin', pack.names(OUT / 'names.bin', chip, order, what))
    known = OUT / 'checks.json'
    checks = json.loads(known.read_text()) if known.exists() else {'scenes': {}}
    checks['nets'], checks['names'] = check.of_def(data / 'layout.def')
    for n in names:
        rows = replay.rows_of(recording(data, n))
        clocks, moves, head = scene(n, runs[n][1], registers, rows)
        lit = {k: list(v) for k, v in runs[n][0][0].items()}
        checks['scenes'][n] = runs[n][2]
        print(f'{n}.bin', pack.scene(OUT / f'{n}.bin', order, lit, clocks, moves, **head), head['engines'], len(clocks), 'clocks', flush=True)
    known.write_text(json.dumps(checks, indent=1, sort_keys=True) + '\n')


if __name__ == '__main__':
    main()
