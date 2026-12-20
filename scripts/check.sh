#!/usr/bin/env bash
# Everything that must pass before a commit:
#   1. Generated Verilog is up to date with hw/
#   2. Hardcaml expect tests
#   3. Verilator lint of the generated Verilog
#   4. cocotb tests (RTL)
#   5. Python model tests
#   6. Lockstep: RTL engine block against the golden model (default run)
#   7. Formal (SymbiYosys)
# The sigrok oracle runs inside the Python and cocotb tests.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

step() { printf '\n== %s ==\n' "$*"; }

step "generated Verilog"
scripts/gen.sh --check

step "Hardcaml expect tests"
(cd hw && dune runtest 2>&1)

step "Verilator lint"
# COMBDLY: Hardcaml emits '<=' inside its 'always @*' case muxes, which acts
# as '='. src/sram_bb.v declares the SRAM macro as a black box.
verilator --lint-only -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-COMBDLY \
  --top-module tt_um_vignesh_nagarajan_vn_chameleon src/chameleon.v src/sram_bb.v

step "cocotb (RTL)"
(cd test && rm -f results.xml && make -s > sim_build.log 2>&1) || true
if ! python -m cocotb_tools.check_results test/results.xml; then
  tail -40 test/sim_build.log
  exit 1
fi

if [ -d tools/chameleon ]; then
  step "Python tests"
  python -m pytest -q tools
fi

if [ -d test/lockstep ]; then
  step "lockstep (RTL engine block against the golden model)"
  bash scripts/lockstep.sh
fi

if [ -d formal ]; then
  step "formal (SymbiYosys)"
  bash scripts/formal.sh
fi

echo
echo "check.sh: all passed"
