#!/usr/bin/env bash
# Build Chameleon (src/chameleon.v, SRAM model) and Hazard3's JTAG test harness
# into one Verilator model with h2_top.v. Proves they compile side by side.
set -euo pipefail
source ~/asic/env.sh
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../../.."
HZ="$HOME/g5work/Hazard3"
export HDL="$HZ/hdl"
W="$HOME/g5work/h2/cosim"; rm -rf "$W"; mkdir -p "$W"
cp "$ROOT/src/chameleon.v" "$ROOT/test/sram_model/"*.v "$HERE/h2_top.v" "$W/"
HZFILES=$("$HZ/scripts/listfiles" "$HZ/test/sim/tb_common/hdl/tb.f")
HZINC=$("$HZ/scripts/listfiles" -f flati "$HZ/test/sim/tb_common/hdl/tb.f")
cd "$W"
time verilator --cc --build -j 12 --no-timing -Wno-fatal -Wno-lint -Wno-style -Wno-USEBEFOREDECL \
  -DFUNCTIONAL -DSIM -DCONFIG_HEADER='"config_default.vh"' $(printf -- '-I%s ' $HZINC) \
  --top-module h2_top h2_top.v chameleon.v RM_IHPSG13_1P_1024x32_c2_bm_bist.v \
  RM_IHPSG13_1P_core_behavioral_bm_bist.v $HZFILES > build.log 2>&1
echo "verilator exit $?"; grep -c "%Warning" build.log || true; grep "%Error" build.log | head || true
ls -la obj_dir/Vh2_top__ALL.a
