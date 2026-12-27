"""How large is a circuit that speaks one protocol? Synthesis for the chip's cell library.

    python3 judge/area.py FIRST LAST --lib FOLDER [--out FILE]
    python3 judge/area.py merge OUT PART...

FOLDER has the two liberty files that scripts/area.sh uses: the standard cells and the SRAM
macro of the PDK ihp-sg13cmos5l. The flow is that of scripts/area.sh, for the circuits and
for the chip, so the numbers compare. It needs Yosys, and the circuits as in run.py.
"""
import argparse
import concurrent.futures
import json
import os
import re
import statistics
import subprocess
import tempfile

import run as judge

CELLS = 'sg13cmos5l_stdcell_typ_1p20V_25C.lib'
SRAM = 'RM_IHPSG13_1P_1024x32_c2_bm_bist_typ_1p20V_25C.lib'
TOP = 'tt_um_vignesh_nagarajan_vn_chameleon'


def synth(files, lib, top=None):
    """{module: (area in um2, cells)}"""
    cells, sram = os.path.join(lib, CELLS), os.path.join(lib, SRAM)
    macro = 'read_liberty -lib %s; ' % sram if top else ''
    script = macro + 'read_verilog -sv %s; synth %s; dfflibmap -liberty %s; abc -liberty %s; ' \
        'opt_clean -purge; tee -o STAT stat -liberty %s%s' % (
            ' '.join(files), '-flatten -top ' + top if top else '', cells, cells, cells,
            ' -liberty ' + sram if top else '')
    with tempfile.TemporaryDirectory() as d:
        stat = os.path.join(d, 'stat')
        subprocess.run(['yosys', '-q', '-p', script.replace('STAT', stat)], check=True, capture_output=True)
        with open(stat) as f:
            text = f.read()
    out = {}
    for part in re.split(r'^=== ', text, flags=re.M)[1:]:
        name = part.split()[0]
        area = re.search(r"Chip area for (?:top )?module '\\%s': ([\d.]+)" % re.escape(name), part)
        count = re.search(r'Number of cells:\s+(\d+)', part) or re.search(r'^\s*(\d+)\s+\S+\s+cells', part, re.M)
        if area:
            out[name] = float(area[1]), int(count[1])
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument('args', nargs='+')
    a.add_argument('--lib')
    a.add_argument('--out')
    a.add_argument('--jobs', type=int, default=os.cpu_count())
    o = a.parse_args()
    if o.args[0] == 'merge':
        rows, chip = [], None
        for path in o.args[2:]:
            with open(path) as f:
                part = json.load(f)
            rows, chip = rows + part['rows'], part['chip']
        rows.sort(key=lambda r: r['index'])
        return save(o.args[1], chip, rows)
    first, last = map(int, o.args)
    named = judge.named_sheets('protocols', judge.beacon('random-protocols'), first, last)
    folder = os.environ.get('CIRCUITS') or os.path.join(judge.BUILD, 'circuits-protocols-' + judge.beacon('random-protocols')[:12])
    if not os.environ.get('CIRCUITS'):
        judge.generate(named, folder)
    files = [os.path.join(folder, n + '.v') for n, _ in named]
    parts = [files[i::o.jobs * 4] for i in range(o.jobs * 4)]
    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        chip = pool.submit(synth, [os.path.join(judge.ROOT, 'src', 'chameleon.v')], o.lib, TOP)
        area = {}
        for found in pool.map(lambda p: synth(p, o.lib), [p for p in parts if p]):
            area.update(found)
        chip = chip.result()[TOP]
    rows = [dict(index=int(n[1:]), code=s['code']['name'], receiver=round(area['judge_rx_' + n][0]),
                 sender=round(area['judge_tx_' + n][0]), cells=area['judge_rx_' + n][1] + area['judge_tx_' + n][1])
            for n, s in named]
    save(o.out, dict(area=round(chip[0]), cells=chip[1]), rows)


def save(path, chip, rows):
    if path:
        with open(path, 'w', newline='\n') as f:
            f.write('{"chip": %s, "rows": [\n%s\n]}\n' % (json.dumps(chip), ',\n'.join(json.dumps(r) for r in rows)))
    both = sorted(r['receiver'] + r['sender'] for r in rows)
    print('%d protocols. A receiver and a sender: %d to %d um2, half of them below %d. The chip: %d um2' % (
        len(rows), both[0], both[-1], statistics.median(both), chip['area']))
    print('All together: %.1f mm2, %.0f times the chip. %.0f average ones are as large as the chip' % (
        sum(both) / 1e6, sum(both) / chip['area'], chip['area'] / statistics.mean(both)))


if __name__ == '__main__':
    main()
