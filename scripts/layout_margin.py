"""What the open warnings of the routed layout mean, and how much room it has.

    ~/asic/precheck-venv/bin/python scripts/layout_margin.py LOGS PDK RUN

LOGS is the folder with the GDS_logs artifact of a gds run (it holds
runs/wokwi), PDK the folder ihp-sg13cmos5l, RUN the number of the run. Needs
KLayout's Python module, and OpenSTA through udocker's `librelane` container
(scripts/harden.sh makes it). Takes about two minutes. Writes
docs/layout-margin.md and fails if a stripe over the SRAM touches a wrong net.

1. Static timing again, from the final netlist and the extracted wires: the
   slack of every pin that the flow warns about, and the slack of the chip when
   all wires get worse. The first run must give the flow's own numbers.
2. The power stripes over the SRAM. LVS and the timing tools see the SRAM as a
   black box, and a design rule check accepts metal that merges. So this opens
   the SRAM's layout and names each piece of its Metal4 that our metal touches.
3. The connections of the power grid. The flow checks them once, before the step
   that finishes the stripes. This runs OpenROAD's check on the final layout.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import klayout.db as kdb

ROOT = Path(__file__).resolve().parent.parent
TOP = 'tt_um_vignesh_nagarajan_vn_chameleon'
MACRO = 'RM_IHPSG13_1P_1024x32_c2_bm_bist'
AT, HEIGHT, WIDTH = (3.36, 3.78), 336.46, 416.64    # the SRAM in the die, flipped in y
PERIOD = 16.667
METAL4, VIA3, TOPVIA1 = 50, 49, 125
RUNS = [('slow', 1), ('slow', 1.05), ('slow', 1.1), ('slow', 1.2),
        ('typ', 1), ('typ', 1.4), ('fast', 0.8), ('fast', 1), ('fast', 1.2)]


def warnings(run):
    """{kind: [(pin, limit, value)]} from the flow's report in the slow corner."""
    report = next(run.glob('*-openroad-stapostpnr')) / 'nom_slow_1p08V_125C' / 'checks.rpt'
    out, kind = {'slew': [], 'fanout': [], 'capacitance': []}, None
    for line in report.read_text().splitlines():
        if line.startswith('max '):
            kind = line.split()[1]
        if '(VIOLATED)' in line and kind in out:
            pin, limit, value = line.split()[:3]
            out[kind].append((pin, float(limit), float(value)))
    return out


def grid(run):
    """{net: (shapes and cells without a connection, [box of a shape that touches the SRAM])}"""
    work = Path(tempfile.mkdtemp(dir=Path.home() / 'build'))
    shutil.copy(next((run / 'final' / 'odb').glob('*.odb')), work / 'top.odb')
    (work / 'run.tcl').write_text('read_db /work/top.odb\nforeach net {VPWR VGND} {\n'
                                  '  catch {check_power_grid -net $net -error_file /work/$net.rpt}\n  puts "DONE $net"\n}\nexit\n')
    text = subprocess.run(['udocker', '--quiet', 'run', '--nobanner', f'--volume={work}:/work', 'librelane',
                           'openroad', '-exit', '/work/run.tcl'], check=True, capture_output=True, text=True).stdout
    out, seen = {}, text.split('DONE ')
    for net, part in zip(('VPWR', 'VGND'), seen):
        loose = len(re.findall(r'PSM-003[789]', part))
        touch = re.findall(r'PSM-0043\] Shorted shape on net \S+ to instance sram at \((\S+)um, (\S+)um\) - '
                           r'\((\S+)um, (\S+)um\), layer: Metal4', part)
        # Either the check says that all is connected, or every complaint is one of these.
        assert 'PSM-0040' in part or loose or touch, part[-500:]
        assert len(re.findall(r'WARNING PSM', part)) == loose + len(touch), part[-500:]
        out[net] = loose, touch
    assert len(out) == 2 and len(seen) == 3
    shutil.rmtree(work)
    return out


def timing(run, pdk, pins):
    """{(corner, wires): {'setup': ..., 'hold': ..., pin: (setup, hold)}}"""
    work = Path(tempfile.mkdtemp(dir=Path.home() / 'build'))
    final = run / 'final'
    shutil.copy(next((final / 'nl').glob('*.nl.v')), work / 'top.nl.v')
    shutil.copy(next((final / 'sdc').glob('*.sdc')), work / 'top.sdc')
    shutil.copy(ROOT / 'scripts' / 'layout_margin.tcl', work)
    spef = next((final / 'spef' / 'nom').glob('*.spef')).read_text()
    jobs = []
    for corner, k in RUNS:
        # The units of the file scale every resistance and every capacitance.
        text = spef.replace('*C_UNIT 1 PF', f'*C_UNIT {k} PF').replace('*R_UNIT 1 OHM', f'*R_UNIT {k} OHM')
        assert k == 1 or text != spef
        (work / f'{k}.spef').write_text(text)
        jobs.append(f'PINS={",".join(pins)} CORNER={corner} SPEF={k}.spef '
                    f'sta -no_splash -exit layout_margin.tcl > {corner}_{k}.log 2>&1 &')
    lines = [' '.join(jobs[k:k + 3]) + ' wait' for k in range(0, len(jobs), 3)]
    (work / 'run.sh').write_text('cd /work\n' + '\n'.join(lines) + '\n')
    subprocess.run(['udocker', '--quiet', 'run', '--nobanner', f'--volume={pdk}:/pdk', f'--volume={work}:/work',
                    'librelane', 'bash', '/work/run.sh'], check=True)
    out = {}
    for corner, k in RUNS:
        got = out[corner, k] = {}
        for line in (work / f'{corner}_{k}.log').read_text().splitlines():
            part = line.split()
            if part[:1] == ['RESULT']:
                got[part[1]] = float(part[2])
            elif part[:1] == ['PIN']:
                got[part[1]] = tuple(float(v) for v in part[2:4])
        assert 'setup' in got, f'no result in {work}/{corner}_{k}.log'
    shutil.rmtree(work)
    return out


def stripes(run, pdk):
    """What our metal over the SRAM touches in it: a list of sets of net names
    for each connected piece, and the number of vias of ours that land there."""
    def layer(layout, cell, number):
        return kdb.Region(cell.begin_shapes_rec(layout.find_layer(number, 0))).merged()

    def box(layout, *um):
        return kdb.Region(kdb.Box(*[round(v / layout.dbu) for v in um]))

    chip, sram = kdb.Layout(), kdb.Layout()
    chip.read(str(next((run / 'final' / 'klayout_gds').glob('*.gds'))))
    sram.read(str(pdk / 'libs.ref/sg13cmos5l_sram/gds' / f'{MACRO}.gds'))
    assert chip.dbu == sram.dbu
    d = chip.dbu
    top = chip.cell(TOP)
    inside = [i for i in top.each_inst() if i.cell.name.startswith(MACRO)]
    assert len(inside) == 1
    place = inside[0].trans
    # Our own metal: the chip without the SRAM's cell. The SRAM's: from the PDK.
    own = {n: layer(sram, sram.top_cell(), n).transformed(place) for n in (METAL4, VIA3, TOPVIA1)}
    inside[0].delete()
    ours = {n: layer(chip, top, n) for n in (METAL4, VIA3, TOPVIA1)}
    die = box(chip, AT[0], AT[1], AT[0] + WIDTH, AT[1] + HEIGHT)

    nets = {}
    lef = (pdk / 'libs.ref/sg13cmos5l_sram/lef' / f'{MACRO}.lef').read_text()
    for pin in re.finditer(r'\n  PIN (V\S+)\n(.*?)\n  END \1', lef, re.S):
        r = kdb.Region()
        for rect in re.finditer(r'RECT ([\d. -]+?) ;', pin[2]):
            r.insert(kdb.Box(*[round(float(v) / d) for v in rect[1].split()]))
        nets[pin[1]] = r.transformed(place)

    pieces = []
    over = ours[METAL4] & die
    for piece in over.merged().each():
        touched = own[METAL4].interacting(kdb.Region(piece))
        names = set()
        for polygon in touched.each():
            found = {n for n, r in nets.items() if not r.interacting(kdb.Region(polygon)).is_empty()}
            names |= found or {'not a supply'}
        pieces.append((names, touched.count()))
    # A via of ours inside the SRAM would reach metal below or above Metal4.
    margin = round(3 / d)
    vias = sum((ours[n] & die.sized(-margin)).count() for n in (VIA3, TOPVIA1))
    return pieces, vias


def main():
    logs, pdk, number = Path(sys.argv[1]), Path(os.path.realpath(sys.argv[2])), sys.argv[3]
    run = logs / 'runs' / 'wokwi'
    warned = warnings(run)
    pins = [p for kind in warned.values() for p, _, _ in kind]
    with ThreadPoolExecutor() as pool:
        a, b = pool.submit(timing, run, pdk, pins), pool.submit(stripes, run, pdk)
        slack, (pieces, vias) = a.result(), b.result()
    flow = json.loads((run / 'final' / 'metrics.json').read_text())
    for mine, theirs in ((slack['slow', 1]['setup'], flow['timing__setup__ws']),
                         (slack['fast', 1]['hold'], flow['timing__hold__ws'])):
        if abs(mine - theirs) > 0.0005:
            sys.exit(f'this run gives {mine}, the flow gave {theirs}')

    supplies, ground = {'VDD!', 'VDDARRAY!'}, {'VSS!'}
    wrong = [names for names, _ in pieces if names and not (names <= supplies or names <= ground)]
    joined = sum(names == supplies for names, _ in pieces)
    if wrong or vias:
        sys.exit(f'our metal over the SRAM touches {wrong}, vias {vias}')
    power = grid(run)
    crossings = power['VPWR'][1]
    if any(loose for loose, _ in power.values()) or power['VGND'][1] or len(crossings) != joined:
        sys.exit(f'the power grid of the final layout: {power}')
    assert len({(y0, y1) for _, y0, _, y1 in crossings}) == 1, 'crossings in more than one row'
    early = flow['design__power_grid_violation__count']
    boxes = next(run.glob('*-magic-spiceextraction')) / 'feedback.txt'
    overlaps = re.findall(r'^box (.*)\nfeedback add "(.*?)"', boxes.read_text(), re.M)
    assert {t for _, t in overlaps} == {'Illegal overlap between obsm4 and metal4 (types do not connect)'}
    assert len({tuple(b.split()[1::2]) for b, _ in overlaps}) == 1, 'overlaps in more than one row'

    lib = (pdk / 'libs.ref/sg13cmos5l_sram/lib' / f'{MACRO}_slow_1p08V_125C.lib').read_text()
    dout = lib[lib.index('bus(A_DOUT)'):]
    loads = [float(v) for v in re.search(r'index_2\("([^"]+)"', dout)[1].split(',')]
    row = [float(v) for v in re.search(r'values \("([^"]+)"', dout)[1].split(',')]
    slope = (row[-1] - row[-2]) / (loads[-1] - loads[-2])

    def least(kind, corner, which):
        return min(slack[corner, 1][p][which] for p, _, _ in warned[kind])

    cap, slew = warned['capacitance'], warned['slew']
    assert all(p.startswith('sram/A_DOUT') for p, _, _ in cap)
    over = max(v - limit for _, limit, v in cap)
    s = {k: slack['slow', k]['setup'] for c, k in RUNS if c == 'slow'}
    low, high = max(k for k in s if s[k] >= 0), min(k for k in s if s[k] < 0)
    zero = low + (high - low) * s[low] / (s[low] - s[high])
    out = [
        '# Layout Margin', '',
        'What the open warnings of the layout to submit mean, and how much worse its wires may be.', '',
        f'Made by `scripts/layout_margin.py` from [run {number}](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/{number}). Do not edit. That run is a repeat of the layout to submit, '
        'with the same netlist ([netlist checks](netlist-checks.md#layout-to-submit)).', '',
        'The script runs static timing again on the final netlist and the extracted wires, with OpenSTA. It gives the same worst slacks as the flow '
        f'({slack["slow", 1]["setup"]:+.3f} ns setup, {slack["fast", 1]["hold"]:+.3f} ns hold). All numbers include 0.25 ns of clock uncertainty.', '',
        '## The Warnings', '',
        '| Warning | Count | Where | Least setup slack there (slow corner) | Least hold slack there (fast corner) |', '|---|---|---|---|---|',
        f'| Capacitance | {len(cap)} | All on data outputs of the SRAM | {least("capacitance", "slow", 0):.2f} ns | {least("capacitance", "fast", 1):.2f} ns |',
        f'| Slew | {len(slew)} | Logic, slow corner only | {least("slew", "slow", 0):.2f} ns | {least("slew", "fast", 1):.2f} ns |',
        f'| Fanout | {len(warned["fanout"])} | {max(v for _, _, v in warned["fanout"]):.0f} loads at most, the limit is {warned["fanout"][0][1]:.0f} | {least("fanout", "slow", 0):.2f} ns | {least("fanout", "fast", 1):.2f} ns |',
        f'| Magic overlap | {len(overlaps)} | One row over the SRAM | no timing | no timing |',
        f'| Power grid | {early:,} | Before the stripes are finished; {len(crossings)} in the final layout | no timing | no timing |', '',
        f'**Capacitance.** The SRAM\'s delay table ends at {loads[-1] * 1000:.0f} fF. The worst of these outputs drives {max(v for _, _, v in cap) * 1000:.0f} fF, so the tool extrapolates. '
        f'At the slope of the end of the table that is {over * slope:.2f} ns. The paths have {least("capacitance", "slow", 0):.1f} ns to spare.', '',
        f'**Slew.** The library describes edges of up to {slew[0][1]:.2f} ns. The slowest one here takes {max(v for _, _, v in slew):.2f} ns, and the delay behind it is extrapolated too. '
        f'The error on any of these paths would have to be larger than {least("slew", "slow", 0):.2f} ns to matter.', '',
        f'**Magic overlaps.** The SRAM has two supply pins in each power column, `VDD!` and `VDDARRAY!`, with a gap between them. Its abstract view blocks Metal4 in that gap. Our stripes cross it on purpose, to feed both pins. '
        'LVS sees the SRAM as a black box, and a design rule check accepts metal that merges, so neither would notice a short to another signal there. So the script opens the SRAM\'s own layout. '
        f'{joined} stripes join `VDD!` to `VDDARRAY!`. No Metal4 of ours touches anything in the SRAM except its supply pins, never a supply and ground together, and no via of ours lands inside it.', '',
        f'**Power grid.** The flow checks that every supply shape is connected, but it does so before the step that draws the stripes over their full length. That gives {early:,} warnings. '
        f'The script runs the same check (OpenROAD, `check_power_grid`) on the final layout. Nothing is unconnected, on either net. The check still names {len(crossings)} shapes on VPWR. '
        f'They are the {joined} stripes of the paragraph above, where they cross the gap between `VDD!` and `VDDARRAY!`.', '',
        '## Worse Wires', '',
        'The flow has one set of wire resistances and capacitances for this PDK, the nominal one. Real wires vary. Here every wire of the chip gets the same factor on both.', '',
        '| Corner | Wires | Setup slack | Hold slack | Highest clock |', '|---|---|---|---|---|']
    names = {'slow': 'Slow (1.08 V, 125 °C)', 'typ': 'Typical (1.20 V, 25 °C)', 'fast': 'Fast (1.32 V, -40 °C)'}
    for corner, k in RUNS:
        got = slack[corner, k]
        out.append(f'| {names[corner]} | x {k:g} | {got["setup"]:+.2f} ns | {got["hold"]:+.3f} ns | {1000 / (PERIOD - got["setup"]):.1f} MHz |')
    out += ['', f'**What it says.** In the slow corner the chip keeps 60 MHz with wires up to about {100 * (zero - 1):.0f}% worse than nominal. At 20% worse it would run at {1000 / (PERIOD - s[1.2]):.0f} MHz there. '
            f'In the typical corner {slack["typ", 1.4]["setup"]:.1f} ns are left with wires 40% worse. Hold is met in every run.', '',
            'If a chip came out that slow, its clock can go down. Most programs then need another divider. 10BASE-T needs 60 MHz as it is written.', '',
            '## What This Leaves Out', '',
            '- Coupling between wires (crosstalk), and wires that vary against each other.',
            '- Variation between cells on one die, beyond the clock uncertainty.',
            '- The SRAM\'s fast corner is characterized at -55 °C, the cells\' at -40 °C.',
            '- The [supply drop](ir-drop.md) has its own page.', '']
    (ROOT / 'docs' / 'layout-margin.md').write_text('\n'.join(out), encoding='utf-8')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
