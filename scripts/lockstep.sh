#!/usr/bin/env bash
# Lockstep run (PLAN section 7, level L2): the RTL engine block and the Python
# golden model execute the same programs and host actions, compared every
# clock. Builds the engine block Verilog with the Hardcaml generator, then
# runs the cocotb harness in test/lockstep.
#
#   scripts/lockstep.sh                  # default run
#   LOCKSTEP_SEED=123 LOCKSTEP_PROGRAMS=50 LOCKSTEP_CLOCKS=5000 scripts/lockstep.sh
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

mkdir -p test/lockstep/gen
(cd hw && dune build 2>&1)
(cd hw && dune exec --no-print-directory ./bin/generate.exe engine_block) \
  > test/lockstep/gen/engine_block.v

cd test/lockstep
rm -f results.xml
make -s 2>&1 | tee sim_build.log | grep -E 'lockstep|PASS|FAIL|XFAIL|Error|error|TESTS=' || true
python -m cocotb_tools.check_results results.xml
