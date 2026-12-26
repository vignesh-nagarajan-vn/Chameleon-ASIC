#!/usr/bin/env bash
# Everything that must pass before a commit:
#   1. Generated Verilog is up to date with hw/
#   2. Hardcaml expect tests
#   3. Verilator lint of the generated Verilog
#   4. cocotb tests (RTL)
#   5. Python model tests
#   6. Lockstep: RTL engine block against the golden model (default run)
#   7. Formal (SymbiYosys)
#   8. H1 USB demo tests (demos/usb)
# CHAMELEON_NO_OCAML=1 skips the steps that need OCaml and Hardcaml (1, 2, 6
# and 7), for cloud sessions without them (scripts/setup_cloud.sh). That is
# not a full check: say so when reporting it.
# The sigrok oracle runs inside the Python and cocotb tests.
# Steps 3 to 8 do not depend on each other. scripts/check_jobs.py runs them side
# by side, one job per core (CHECK_JOBS to change that), with logs in .check/.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

step() { printf '\n== %s ==\n' "$*"; }

NO_OCAML="${CHAMELEON_NO_OCAML:-0}"
skip() { printf '\n== %s ==\nSKIPPED: CHAMELEON_NO_OCAML=1\n' "$*"; }

if [ "$NO_OCAML" = 1 ]; then
  skip "generated Verilog"
  skip "Hardcaml expect tests"
else
  step "generated Verilog"
  bash scripts/gen.sh --check

  step "Hardcaml expect tests"
  (cd hw && dune runtest 2>&1)
fi

if [ "$NO_OCAML" != 1 ]; then
  step "Verilog for lockstep and formal"
  mkdir -p test/lockstep/gen formal/build
  for target in engine_block engine_core engine_fifo lane crossbar host_spi; do
    (cd hw && dune exec --no-print-directory ./bin/generate.exe "$target") \
      > "formal/build/$target.v"
  done
  cp formal/build/engine_block.v formal/build/engine_core.v test/lockstep/gen/
  python3 scripts/formal_shell.py formal/build
  python3 formal/isa/open_block.py formal/build/engine_block.v formal/build/engine_open.v
fi

# COMBDLY is off in the lint: Hardcaml emits '<=' inside its 'always @*' case
# muxes, which acts as '='. src/sram_bb.v declares the SRAM macro as a black box.
step "lint, chip tests, Python tests, H1 tests, lockstep, formal"
if [ "$NO_OCAML" = 1 ]; then
  python scripts/check_jobs.py --no-ocaml --jobs "${CHECK_JOBS:-$(nproc)}"
  echo
  echo "check.sh: passed, but without the OCaml steps (not a full check)"
  exit 0
fi
python scripts/check_jobs.py --jobs "${CHECK_JOBS:-$(nproc)}"

echo
echo "check.sh: all passed"
