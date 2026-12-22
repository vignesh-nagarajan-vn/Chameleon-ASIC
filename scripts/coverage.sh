#!/usr/bin/env bash
# Run the normal chip suite with Verilator instrumentation. Keep fresh binaries
# and counters separate from the Icarus builds and previous coverage runs.
#
#   scripts/coverage.sh
#   COVERAGE_JOBS=4 scripts/coverage.sh            # modules side by side
#   OSS_CAD_SUITE=/opt/oss/oss-cad-suite scripts/coverage.sh
#
# OSS_CAD_SUITE takes only Verilator from there. Its own cocotb and Python
# must stay out of PATH: they lack pysigrok, so the sigrok tests would skip.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export CHAMELEON="$PWD"
source scripts/env.sh
jobs="${COVERAGE_JOBS:-2}"
build=$(mktemp -d "${TMPDIR:-/tmp}/chameleon-coverage.XXXXXXXX")
echo "Coverage build and logs in $build"
mkdir -p "$build/bin" "$build/results" "$build/data" "$build/logs"
if [ -n "${OSS_CAD_SUITE:-}" ]; then
  for tool in verilator verilator_coverage; do
    printf '#!/bin/sh\nexec "%s/bin/%s" "$@"\n' "$OSS_CAD_SUITE" "$tool" > "$build/bin/$tool"
    chmod +x "$build/bin/$tool"
  done
  export PATH="$build/bin:$PATH"
fi
cd test
export COMPILE_ARGS="--timing --coverage-line --coverage-toggle --coverage-underscore -Wno-COMBDLY"
export build
# One binary, then one simulation per test module. Verilator adds up the
# counters of the separate runs.
make -s SIM=verilator GATES=no SIM_BUILD="$build/obj" BUILD_ARGS="-j$jobs" \
    "$build/obj/Vtop" > "$build/logs/build.log" 2>&1
run_module() {
  make -s SIM=verilator GATES=no SIM_BUILD="$build/obj" COCOTB_TEST_MODULES="$1" \
      COCOTB_RESULTS_FILE="$build/results/$1.xml" \
      COCOTB_PLUSARGS="+verilator+coverage+file+$build/data/$1.dat" \
      > "$build/logs/$1.log" 2>&1
}
export -f run_module
modules=$(sed -n 's/^COCOTB_TEST_MODULES = //p' Makefile | tr ',' '\n')
# The slowest modules start first, so that none of them runs alone at the end.
slow='^test_(tables|crossbar_sweep|eth10|eth10_rx|demoboard|lane_matrix)_chip$'
modules=$(echo "$modules" | grep -E "$slow"; echo "$modules" | grep -vE "$slow")
echo "$modules" | xargs -P "$jobs" -I{} bash -c 'run_module {} || echo "FAILED {}"'
for m in $modules; do
  python -m cocotb_tools.check_results "$build/results/$m.xml"
done
verilator_coverage --write "$build/coverage.dat" "$build"/data/*.dat
verilator_coverage --filter-type line --write-info "$build/lines.info" "$build/coverage.dat"
python ../scripts/coverage_report.py "$build" > "$build/summary.txt" || {
  cat "$build/summary.txt"
  exit 1
}
mkdir -p ../docs/coverage
cp "$build/summary.txt" ../docs/coverage/
cat "$build/summary.txt"
