#!/usr/bin/env bash
# Gate-level simulation: the cocotb suite against the hardened netlist from the
# last scripts/harden.sh run, with the PDK's standard-cell models.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

BUILD="${BUILD:-$HOME/build/chameleon}"
top=tt_um_vignesh_nagarajan_vn_chameleon
nl="$BUILD/runs/wokwi/final/nl/$top.nl.v"
[ -f "$nl" ] || { echo "no netlist at $nl: run scripts/harden.sh" >&2; exit 1; }

cp "$nl" test/gate_level_netlist.v
cd test
rm -rf sim_build/gl results.xml
make -s GATES=yes > sim_build_gl.log 2>&1 || true
if ! python -m cocotb_tools.check_results results.xml; then
  tail -40 sim_build_gl.log
  exit 1
fi
grep -E "TESTS=" sim_build_gl.log | tail -1
echo "gl.sh: gate-level tests passed"
