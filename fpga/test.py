#!/usr/bin/env python3
"""The chip tests of test/ on the design as it is mapped to the FPGA.

    fpga/build.sh synth && python3 fpga/test.py [--jobs 4] [--only REGEX]

The netlist after mapping (build/netlist.v: lookup tables, carry chains, flip-flops, block
RAM) runs in Icarus with the cell models that come with Yosys. sim/cells.v has the two
that Yosys leaves empty, sim/board.v connects the tests to the pads. The tests are the
ones that run on the chip, unchanged. --plant FAULT damages the netlist first, and the
tests have to notice. YOSYS_CONFIG names the yosys-config of the Yosys that
made the netlist, or YOSYS_SHARE a copy of its library.
"""
import argparse, os, re, subprocess, sys, time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, BUILD = HERE.parent, HERE / 'build'
TESTS = {  # module: what it is, and one test of it if the module is long
    'test': ('UART out, program memory, debug, flags', ''),
    'test_uart_rx_chip': ('UART in', ''),
    'test_spi_controller_chip': ('SPI controller', ''),
    'test_spi_target_chip': ('SPI target', ''),
    'test_i2c_controller_chip': ('I2C controller', ''),
    'test_i2c_target_chip': ('I2C target', ''),
    'test_lane_chip': ('a lane between two engines', ''),
    'test_can_chip': ('CAN, with CRC and stuffing in a lane', ''),
    'test_usb_chip': ('USB low speed', ''),
    'test_mem_chip': ('programs that read and write the memory', ''),
    'test_i2c_break_chip': ('a breakpoint on an I2C bus', 'chip_i2c_break_edit_read'),
    'test_bringup': ('the power-up script of bringup/', ''),
}
FAULTS = {  # name: (pattern, replacement) in the netlist, once
    'lut': (r"(LUT4 #\(\s*\.INIT\(16')h(?!0000|ffff)(\w{4})", lambda m: m[1] + 'h%04x' % (int(m[2], 16) ^ 0xffff)),
    'memory': (r'\.ADA4\(.*?\),', ".ADA4(1'h0),"),
}


def yosys_share():
    if 'YOSYS_SHARE' in os.environ:
        return Path(os.environ['YOSYS_SHARE'])
    out = subprocess.run([os.environ.get('YOSYS_CONFIG', 'yosys-config'), '--datdir'], capture_output=True, text=True, check=True)
    return Path(out.stdout.strip())


def run(module, only, sources, tag):
    results = BUILD / f'{tag}{module}.xml'
    results.unlink(missing_ok=True)
    share = yosys_share()
    args = ['make', '-s', 'FST=-none', 'SRAM_MODEL=', 'SRC_DIR=' + str(HERE), f'SIM_BUILD={BUILD}/sim-{tag}{module}',
            'PROJECT_SOURCES=' + ' '.join(sources), f'COCOTB_RESULTS_FILE={results}', 'COCOTB_TEST_MODULES=' + module,
            f'COMPILE_ARGS=-DSIM -DNO_INCLUDES -I{share}/ecp5']
    if only:
        args.append(f'COCOTB_TEST_FILTER={only}$$')
    start = time.time()
    with open(BUILD / f'{tag}{module}.log', 'w') as log:
        code = subprocess.run(args, cwd=ROOT / 'test', env={**os.environ, 'PWD': str(ROOT / 'test')}, stdout=log,
                              stderr=subprocess.STDOUT).returncode
    try:
        cases = list(ET.parse(results).iter('testcase'))
    except (OSError, ET.ParseError):
        cases = []
    bad = [c.get('name') for c in cases if c.find('failure') is not None or c.find('error') is not None]
    done = sum(c.find('skipped') is None for c in cases)
    return module, done, bad, code, time.time() - start


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--jobs', type=int, default=os.cpu_count())
    p.add_argument('--only', default='')
    p.add_argument('--plant', choices=FAULTS)
    a = p.parse_args()
    netlist, tag = BUILD / 'netlist.v', ''
    if a.plant:
        tag = a.plant + '-'
        text, n = re.subn(*FAULTS[a.plant], netlist.read_text(), count=1, flags=re.S)
        assert n == 1
        netlist = BUILD / f'netlist-{a.plant}.v'
        netlist.write_text(text)
    share = yosys_share()
    # The library's file has models of all cells and empty ones for the two in sim/cells.v.
    cells = (share / 'ecp5' / 'cells_sim.v').read_text()
    cells = re.sub(r'module DP16KD.*?endmodule', '', cells, flags=re.S)
    (BUILD / 'library.v').write_text(cells)
    (BUILD / 'simcells.v').write_text((share / 'simcells.v').read_text())
    sources = [f'build/{netlist.name}', 'build/library.v', 'build/simcells.v', 'sim/cells.v', 'sim/board.v']
    tests = {m: t for m, t in TESTS.items() if re.search(a.only, m)}
    failed = total = noticed = 0
    with ThreadPoolExecutor(a.jobs) as pool:
        for module, done, bad, code, took in pool.map(lambda m: run(m, tests[m][1], sources, tag), tests):
            ok = done and not bad and code == 0
            failed += not ok
            total += done
            noticed += len(bad)
            print(f"{'PASS' if ok else 'FAIL'}  {module:26} {done:2} tests {took:5.0f} s  {tests[module][0]}"
                  + (f'  {bad}' if bad else ''), flush=True)
            if not done:
                print(''.join((BUILD / f'{tag}{module}.log').read_text(errors='replace').splitlines(True)[-15:]))
    print(f'{total} tests in {len(tests)} modules, {failed} modules failed')
    if a.plant:
        # A simulation that does not start notices nothing: a test has to run and fail.
        print('the planted fault is noticed' if noticed else 'THE PLANTED FAULT IS NOT NOTICED')
        return not noticed
    return failed > 0


if __name__ == '__main__':
    sys.exit(main())
