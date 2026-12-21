#!/usr/bin/env bash
# Lockstep run (PLAN section 7, level L2): the RTL and the Python golden model
# execute the same programs and host actions, compared every clock. Builds
# the engine block and the engine core (block plus lanes) with the Hardcaml
# generator, then runs the cocotb harness in test/lockstep on both.
#
#   scripts/lockstep.sh                  # default run, both tops
#   LOCKSTEP_TOPS=core scripts/lockstep.sh
#   LOCKSTEP_SEED=123 LOCKSTEP_PROGRAMS=50 LOCKSTEP_CLOCKS=5000 scripts/lockstep.sh
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

mkdir -p test/lockstep/gen
(cd hw && dune build 2>&1)
(cd hw && dune exec --no-print-directory ./bin/generate.exe engine_block) \
  > test/lockstep/gen/engine_block.v
(cd hw && dune exec --no-print-directory ./bin/generate.exe engine_core) \
  > test/lockstep/gen/engine_core.v

cd test/lockstep
status=0
for top in ${LOCKSTEP_TOPS:-block core}; do
  if [ "$top" = core ]; then results=results_core.xml; else results=results.xml; fi
  rm -f "$results"
  echo "-- lockstep on the engine $top"
  LOCKSTEP_TOP=$top COCOTB_RESULTS_FILE=$results make -s 2>&1 \
    | tee "sim_build_$top.log" \
    | grep -E 'lockstep|PASS|FAIL|XFAIL|Error|error|TESTS=' || true
  python -m cocotb_tools.check_results "$results" || status=1
done
exit $status
