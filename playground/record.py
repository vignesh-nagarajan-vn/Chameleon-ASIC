"""Record the pins of the chip while one RTL chip test of each sealed protocol
runs, for the page to replay (replays.mjs).

The tests run as they are, from a copy of the repository's folders, on the
generated Verilog under Icarus. record.v is a second top module beside test/tb.v
and writes all pins on every clock. Nothing under test/, src/ or programs/ is
changed. A test that fails gives no recording.

PYTHONPATH=tools python3 playground/record.py [--check] [ID ...]

It needs iverilog and test/requirements.txt, and about five minutes for all of
them on four cores. The files go to playground/recordings/. --check compares
instead of writing."""
import argparse
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from recording import FOLDER, pack

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "playground" / ".build" / "record"
# One passing test for each protocol of docs/prereg/list.txt, in its order.
TESTS = {
    "sda2506": "chip_sda2506",
    "cec": "chip_cec_initiator",
    "qi": "chip_qi_send",
    "rc_encode": "chip_rc_encode_send",
    "morse": "chip_morse_send",
    "em4305": "chip_em4305_write_config",
    "microwire": "chip_microwire_controller",
    "onewire_link": "chip_onewire_overdrive",
    "tlc5620": "chip_tlc5620_controller",
    "ir_nec": "chip_ir_nec_tx",
    "i2s": "chip_i2s_controller",
    "mdio": "chip_mdio_station",
    "dmx512": "chip_dmx512_send",
    "cjtag": "chip_cjtag_probe",
    "tdm_audio": "chip_tdm_controller_8x16",
    "sdcard_sd": "chip_sd_transfer_clock",
    "caliper": "chip_caliper",
    "modbus": "chip_modbus_client_and_server",
    "lin": "chip_lin_commander",
    "sdq": "chip_sdq_nominal_rate",
    "ir_rc5": "chip_rc5_send",
    "wiegand": "chip_wiegand_26",
    "am230x": "chip_am230x_host",
    "swim": "chip_swim_session",
    "dcf77": "chip_dcf77_source_and_receiver",
    "t55xx": "chip_t55xx_reader",
    "ir_sirc": "chip_ir_sirc_tx",
    "pjdl": "chip_pjdl_receive",
    "sle44xx": "chip_sle44xx_real_rate",
    "sae_j1850_vpw": "chip_j1850_frames",
    "dsi": "chip_dsi_controller",
    "dali": "chip_dali_controller",
    "avr_pdi": "chip_avr_pdi_programmer",
    "usb_power_delivery": "chip_usb_pd_contract",
    "ir_rc6": "chip_ir_rc6_tx",
    "aud": "chip_aud_target",
    "em4100": "chip_em4100_tag",
}


def build():
    """A copy of what the tests need, with one simulation binary for all."""
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    ignore = shutil.ignore_patterns("sim_build", "__pycache__", "results.xml", "*.fst")
    for name in ("test", "src", "programs", "tools"):
        shutil.copytree(ROOT / name, WORK / name, ignore=ignore)
    shutil.copy(ROOT / "playground" / "record.v", WORK)
    run_make("test", "chip_id_and_program_memory", "build")


def run_make(module, test, name):
    """Runs one cocotb test. Returns its lines, or None if it did not pass."""
    bench, raw, results = WORK / "test", WORK / f"{name}.txt", WORK / f"{name}.xml"
    sources = [*sorted((bench / "sram_model").glob("*.v"), reverse=True), WORK / "src/chameleon.v",
               WORK / "src/sram_bb.v", bench / "tb.v", WORK / "record.v"]
    log = subprocess.run(
        ["make", "-C", str(bench), "SIM=icarus", "WAVES=0", f"SIM_BUILD={WORK}/sim",
         "VERILOG_SOURCES=" + " ".join(map(str, sources)),
         f"COMPILE_ARGS=-DFUNCTIONAL -DSIM -I{WORK}/src -s record",
         f"COCOTB_TEST_MODULES={module}", f"COCOTB_TEST_FILTER={test}$",
         f"COCOTB_RESULTS_FILE={results}", f"COCOTB_PLUSARGS=+record={raw}"],
        env={**os.environ, "PYTHONPATH": f"{WORK}/tools"}, capture_output=True, text=True)
    (WORK / f"{name}.log").write_text(log.stdout + log.stderr)
    cases = list(ET.parse(results).iter("testcase")) if results.exists() else []
    done = [c for c in cases if c.find("skipped") is None]
    if log.returncode or len(done) != 1 or done[0].find("failure") is not None or done[0].find("error") is not None:
        return None
    return raw.read_text().split()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("ids", nargs="*")
    parser.add_argument("--jobs", type=int, default=os.cpu_count())
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    build()
    FOLDER.mkdir(exist_ok=True)

    def job(name):
        begin = time.time()
        lines = run_make(f"test_{name}_chip", TESTS[name], name)
        if lines is None:
            print(f"{name}: {TESTS[name]} did not pass, see {WORK}/{name}.log", flush=True)
            return False
        data, path = pack(lines), FOLDER / f"{name}.rec"
        same = path.exists() and path.read_bytes() == data
        if not args.check:
            path.write_bytes(data)
        print(f"{name}: {TESTS[name]} passed, {len(lines)} clocks, {len(data)} bytes, "
              f"{'same' if same else 'DIFFERENT' if args.check else 'written'}, {time.time() - begin:.0f} s", flush=True)
        return same or not args.check

    with ThreadPoolExecutor(args.jobs) as pool:
        if not all(list(pool.map(job, args.ids or TESTS))):
            sys.exit(1)


if __name__ == "__main__":
    main()
