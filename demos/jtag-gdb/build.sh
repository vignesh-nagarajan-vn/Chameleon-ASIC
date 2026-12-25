#!/usr/bin/env bash
# Builds everything the H2 demo needs into demos/jtag-gdb/build/:
#   - Hazard3 at a pinned commit (fetched once, Apache-2.0, not vendored)
#   - the Verilator model of h2_top with the C++ harness
#   - the load file for programs/jtag and the RISC-V test program
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
B="$HERE/build"
HAZARD3_URL=https://github.com/Wren6991/Hazard3.git
HAZARD3_REV=8af992930f71a69b0e06c38734c1094f41a05ca0
mkdir -p "$B"

if [ ! -d "$B/hazard3/.git" ]; then
  git clone -q "$HAZARD3_URL" "$B/hazard3"
fi
git -C "$B/hazard3" checkout -q "$HAZARD3_REV"

H="$B/hazard3/hdl"
HZ_FILES=$(sed -n 's/^file //p' "$H/hazard3.f" | sed "s|^|$H/|")
DBG_FILES="$H/debug/dm/hazard3_dm.v $H/debug/dtm/hazard3_jtag_dtm.v $H/debug/dtm/hazard3_jtag_dtm_core.v
  $H/debug/cdc/hazard3_apb_async_bridge.v $H/debug/cdc/hazard3_reset_sync.v $H/debug/cdc/hazard3_sync_1bit.v"

if [ ! -x "$B/obj/Vh2_top" ] || [ -n "$(find "$HERE/harness.cpp" "$HERE/link.h" "$HERE/rtl" "$ROOT/src/chameleon.v" -newer "$B/obj/Vh2_top" 2>/dev/null)" ]; then
  echo "build: verilating h2_top (Chameleon + Hazard3)"
  verilator --cc --exe --build -j "$(nproc)" -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module h2_top -Mdir "$B/obj" -I"$H" \
    -CFLAGS "-O2" \
    "$ROOT/src/chameleon.v" "$HERE/rtl/sram_macro.v" "$HERE/rtl/ahb_ram.v" \
    "$HERE/rtl/hazard3_soc.v" "$HERE/rtl/h2_top.v" \
    $HZ_FILES $DBG_FILES "$HERE/harness.cpp" > "$B/verilator.log" 2>&1 \
    || { tail -40 "$B/verilator.log"; exit 1; }
fi

python3 "$HERE/mkload.py" > "$B/jtag.load"
make -s -C "$HERE/fw" OUT="$B"
echo "build: done"
