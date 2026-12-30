"""Runs a chip test module in tb.v of this folder: the RTL with slow wires around it."""
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
WORK = Path(os.environ.get('SLOW_WORK', HERE / 'build'))
SOURCES = [ROOT / 'test/sram_model/RM_IHPSG13_1P_1024x32_c2_bm_bist.v',
           ROOT / 'test/sram_model/RM_IHPSG13_1P_core_behavioral_bm_bist.v',
           ROOT / 'src/chameleon.v', ROOT / 'src/sram_bb.v', HERE / 'tb.v']


def words(lines):
    """The file of tb.v for a list of (inputs, drivers, clocks late at the chip, clocks late at the test).
    A driver is 0 to 7 for a transistor that pulls while the pin of uo_out is low, 8 to 15 for uio, and 16 to 23
    for a transistor that pulls while the pin of uo_out is high."""
    file = [0] * 48
    for inputs, drivers, late_in, late_out in lines:
        for i in inputs:
            file[i] = late_in
        for d in drivers:
            k = d - 16 if d > 15 else d
            file[16 + k] = late_out
            file[32 + k] = sum(1 << i for i in inputs) | (d > 15) << 16
    return ''.join(f'{w:x}\n' for w in file)


def run(module, tag, lines=None, watch=None, tests=None, limit=3000, falls=None, noise=0, seed=1, filter_clocks=0):
    """{test: '' if it passed, else why not}. Stops if no test ran. `falls`: a file for the falling edges."""
    WORK.mkdir(parents=True, exist_ok=True)
    result, args = WORK / f'{tag}.xml', []
    result.unlink(missing_ok=True)
    if lines:
        (WORK / f'{tag}.hex').write_text(words(lines))
        args.append(f'+slow={WORK}/{tag}.hex')
    if watch:
        Path(watch).unlink(missing_ok=True)
        args.append(f'+watch={watch}')
    if noise:
        args += [f'+noise={noise}', f'+seed={seed}']
    if falls:
        args.append(f'+falls={falls}')
    more = ['COCOTB_TEST_FILTER=(' + '|'.join(tests) + ')$'] if tests else []
    with open(WORK / f'{tag}.log', 'w') as log:
        try:
            subprocess.run(['make', '-s', 'FST=-none', f'SIM_BUILD={WORK}/rtl', f'COCOTB_RESULTS_FILE={result}',
                            'VERILOG_SOURCES=' + ' '.join(map(str, SOURCES)), 'PLUSARGS=' + ' '.join(args),
                            f'COCOTB_TEST_MODULES={module}' if not filter_clocks else 'COCOTB_TEST_MODULES=slow_filter', *more], cwd=ROOT / 'test', stdout=log,
                           stderr=subprocess.STDOUT, timeout=limit, env={**os.environ, 'PYTHONPATH': f'{ROOT}/tools:{ROOT}/test:{HERE}', 'SLOW_MODULE': module, 'SLOW_FILTER': str(filter_clocks)})
        except subprocess.TimeoutExpired:
            return {'': f'no end after {limit} s'}
    if not result.exists():
        sys.exit(f'{module}: no result, see {WORK}/{tag}.log')
    out = {}
    for case in ET.parse(result).getroot().iter('testcase'):
        if case.find('skipped') is not None:
            continue
        bad = case.find('failure') if case.find('failure') is not None else case.find('error')
        out[case.get('name')] = '' if bad is None else (bad.get('error_msg') or bad.get('message') or 'failed').split('\n')[0][:200]
    if not out:
        sys.exit(f'{module}: no test ran')
    return out
