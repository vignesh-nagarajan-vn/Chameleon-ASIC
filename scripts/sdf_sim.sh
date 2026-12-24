#!/usr/bin/env bash
# Back-annotate a scratch copy of the gate-level testbench and routed netlist.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$PWD
if [[ ! ${SDF_JOBS:-1} =~ ^[1-9][0-9]*$ ]]; then
    echo "SDF_JOBS must be a positive integer" >&2
    exit 1
fi
top=tt_um_vignesh_nagarajan_vn_chameleon
corner=nom_slow_1p08V_125C
final="${BUILD:-$HOME/build/chameleon}/runs/wokwi/final"
pdk="${PDK:-ihp-sg13cmos5l}"
cell=${pdk#ihp-}
libs="$PDK_ROOT/$pdk/libs.ref"
work=$(mktemp -d "${TMPDIR:-/tmp}/chameleon-sdf.XXXXXXXX")
echo "SDF work directory $work"
ln -s "$root"/{programs,tools,src,bringup,demos} "$work/"
mkdir -p "$work/test" "$work/lib/${cell}_stdcell/verilog"
cp -r test/{Makefile,*.py,tb.v,sram_model} "$work/test/"
ln -s "$libs/${cell}_io" "$work/lib/"
ln -s "$libs/${cell}_stdcell/verilog/${cell}_udp.v" "$work/lib/${cell}_stdcell/verilog/"
cd "$work/test"
python "$root/scripts/sdf_prepare.py" "$final/nl/$top.nl.v" "$final/sdf/$corner/${top}__${corner}.sdf" \
  "$libs/${cell}_stdcell/verilog/${cell}_stdcell.v" "../lib/${cell}_stdcell/verilog/${cell}_stdcell.v"
export COMPILE_ARGS=-gspecify GATES=yes PDK_LIBS_REF="$work/lib"
make -s GATES=yes PDK_LIBS_REF="$PDK_LIBS_REF" sim_build/gl/sim.vvp
python "$root/scripts/sdf_run.py"
