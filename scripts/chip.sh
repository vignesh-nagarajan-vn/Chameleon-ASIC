#!/usr/bin/env bash
# Chip core end-to-end cocotb run (test/chip): generates the chameleon_chip
# Verilog with the SRAM macro instance, lints it with the macro's PDK model,
# then runs the tests on Icarus with that model.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

mkdir -p test/chip/gen
(cd hw && dune build 2>&1)
(cd hw && dune exec --no-print-directory ./bin/generate.exe chip) > test/chip/gen/chip.v

# Lint waivers, each benign:
#   COMBDLY       Hardcaml emits '<=' inside its 'always @*' case muxes; the
#                 result is the same as '='.
#   TIMESCALEMOD  the PDK model has a timescale, the generated Verilog none.
#   SPECIFYIGN    the PDK model's specify block (timing checks).
sram="$PDK_ROOT/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/verilog"
verilator --lint-only -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL \
  -Wno-COMBDLY -Wno-TIMESCALEMOD -Wno-SPECIFYIGN \
  --top-module chameleon_chip test/chip/gen/chip.v \
  "$sram/RM_IHPSG13_1P_1024x32_c2_bm_bist.v" "$sram/RM_IHPSG13_1P_core_behavioral_bm_bist.v"
echo "chip lint clean"

cd test/chip
rm -f results.xml
make -s 2>&1 | tee sim_build.log | grep -E 'chip|PASS|FAIL|Error|error|TESTS=' || true
python -m cocotb_tools.check_results results.xml
