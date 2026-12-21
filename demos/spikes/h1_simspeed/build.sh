#!/usr/bin/env bash
# Build and run speed.cpp. Usage: bash build.sh [clocks]
set -euo pipefail
source ~/asic/env.sh
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../../.."
OUT="$HOME/g5work/vspeed"
rm -rf "$OUT"; mkdir -p "$OUT"
cp "$ROOT/src/chameleon.v" "$ROOT/test/sram_model/"*.v "$HERE/speed.cpp" "$OUT/"
cd "$OUT"
time verilator --cc --exe --build -O3 -j 8 --x-assign fast --x-initial fast --no-timing \
  -Wno-fatal -Wno-lint -Wno-style -DFUNCTIONAL -DSIM \
  --top-module tt_um_vignesh_nagarajan_vn_chameleon \
  chameleon.v RM_IHPSG13_1P_1024x32_c2_bm_bist.v RM_IHPSG13_1P_core_behavioral_bm_bist.v speed.cpp \
  -CFLAGS -O2 > build.log 2>&1 || { tail -30 build.log; exit 1; }
./obj_dir/Vtt_um_vignesh_nagarajan_vn_chameleon "${1:-10000000}"
