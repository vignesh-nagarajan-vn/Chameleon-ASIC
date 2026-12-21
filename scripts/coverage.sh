#!/usr/bin/env bash
# Run the normal chip suite with Verilator instrumentation. Keep fresh binaries
# and counters separate from the Icarus builds and previous coverage runs.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export CHAMELEON="$PWD"
source scripts/env.sh
build=$(mktemp -d "${TMPDIR:-/tmp}/chameleon-coverage.XXXXXXXX")
echo "Coverage build and logs in $build"
cd test
COMPILE_ARGS="--timing --coverage-line --coverage-toggle --coverage-underscore -Wno-COMBDLY" \
    make -s SIM=verilator GATES=no SIM_BUILD="$build/obj" \
    BUILD_ARGS="-j${COVERAGE_JOBS:-2}" COCOTB_RESULTS_FILE="$build/results.xml" \
    COCOTB_PLUSARGS="+verilator+coverage+file+$build/coverage.dat" \
    2>&1 | tee "$build/run.log"
python -m cocotb_tools.check_results "$build/results.xml"
verilator_coverage --filter-type line --write-info "$build/lines.info" "$build/coverage.dat"
python ../scripts/coverage_report.py "$build" > "$build/summary.txt"
mkdir -p ../docs/coverage
cp "$build/summary.txt" ../docs/coverage/
cat "$build/summary.txt"
