#!/usr/bin/env bash
# Builds the board and the programs of this demo into $B.
#
#   bash build.sh                                     fetch everything and build the board
#   bash build.sh app CASE OUT FILES [SETTINGS]       one program with the kernel of Zephyr: OUT/zephyr/zephyr.elf
#       CASE is poll, sleep or dma (zephyr/cases). FILES are the C files, with ; between them
#
# Fetched once, each at a fixed commit, and not in this repository: Hazard3, two I2C controllers, the two
# Python packages that write one of them as Verilog, and Zephyr (kernel, drivers and build system).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
B="${B:-$HERE/build}"
PYTHON="${PYTHON:-python3}"
mkdir -p "$B"

if [ "${1:-}" = app ]; then
  export ZEPHYR_BASE="$B/zephyr" ZEPHYR_TOOLCHAIN_VARIANT=cross-compile
  CROSS_COMPILE="$(command -v "${CROSS:-riscv64-unknown-elf-}gcc")"
  export CROSS_COMPILE="${CROSS_COMPILE%gcc}"
  mkdir -p "$3"
  { cmake -GNinja -S "$HERE/zephyr" -B "$3" -DCASE="$2" -DPROGRAM="$4" -DZEPHYR_MODULES= \
      -DPython3_EXECUTABLE="$("$PYTHON" -c 'import sys; print(sys.executable)')" "${@:5}" &&
    ninja -C "$3" -j "${JOBS:-2}"; } > "$3/build.log" 2>&1 || { tail -n 40 "$3/build.log"; exit 1; }
  exit
fi

fetch() {   # NAME URL COMMIT [PATTERN...]: with patterns, only these files
  local at="$B/$1"
  if [ "$(git -C "$at" rev-parse HEAD 2>/dev/null)" != "$3" ]; then
    echo "build: fetching $1"
    rm -rf "$at"
    git init -q "$at"
    git -C "$at" remote add origin "$2"
    [ $# = 3 ] || git -C "$at" sparse-checkout set --no-cone "${@:4}"
    git -C "$at" fetch -q --depth 1 $([ $# = 3 ] || echo --filter=blob:none) origin "$3"
    git -C "$at" checkout -q FETCH_HEAD
  fi
  [ -z "$(git -C "$at" status --porcelain --untracked-files=no)" ] ||
    { echo "build: $at differs from its commit" >&2; exit 1; }
}
H2="$ROOT/demos/jtag-gdb"
fetch hazard3 "$(sed -n 's/^HAZARD3_URL=//p' "$H2/build.sh")" "$(sed -n 's/^HAZARD3_REV=//p' "$H2/build.sh")"
# The revision before a slave mode was added. That one resets itself when SDA and SCL change within 0.5 us
fetch i2c https://github.com/olofk/i2c 7a1ae54a00bd63303086d9c7ff6fb4d26bf9f7f7
fetch litei2c https://github.com/litex-hub/litei2c 9aadd8b9fab3c70fecd2ecbd718dddabf927fc81
fetch litex https://github.com/enjoy-digital/litex 71ac211488fbd5edb8a544b5992269db70602b90
fetch migen https://github.com/m-labs/migen e19524c963a8342952840983047557707fbe0b6a
fetch zephyr https://github.com/zephyrproject-rtos/zephyr.git 4e66dbffab0d56bca34990519c5d1cdcc98dcf36 \
  '/*' '!/tests/' '!/samples/' '!/doc/' '!/boards/*/' /boards/common/ /boards/shields/ '/boards/**/Kconfig*'   # v4.5.1

[ -s "$B/litei2c.v" ] && [ ! "$HERE/rtl/make_litei2c.py" -nt "$B/litei2c.v" ] ||
  PYTHONPATH="$B/litei2c:$B/litex:$B/migen" "$PYTHON" "$HERE/rtl/make_litei2c.py" "$B/litei2c.v"

if [ ! -x "$B/obj/Vw2c_top" ] || [ -n "$(find "$HERE/harness.cpp" "$HERE/rtl" "$H2/link.h" "$H2/rtl" \
    "$ROOT/demos/wire-to-code/rtl/w2c_top.v" "$ROOT/demos/breakpoints/devices.h" "$ROOT/src/chameleon.v" \
    -newer "$B/obj/Vw2c_top")" ]; then
  echo "build: verilating the chip and the microcontroller"
  HZ="$B/hazard3" D="$B/hazard3/hdl/debug" OC="$B/i2c/rtl/verilog"
  printf '`verilator_config\npublic_flat_rw -module "i2cb_ram" -var "mem"\n' > "$B/open.vlt"     # command l
  rm -rf "$B/obj"
  verilator --cc --exe -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module w2c_top -Mdir "$B/obj" -I"$HZ/hdl" -I"$OC" -CFLAGS "-I$HERE" "$B/open.vlt" \
    "$ROOT/src/chameleon.v" "$H2/rtl/sram_macro.v" "$HERE"/rtl/{ram,i2c_dma,soc}.v "$B/litei2c.v" \
    "$OC"/i2c_master_{top,byte_ctrl,bit_ctrl}.v "$HZ/example_soc/soc/peri/hazard3_riscv_timer.v" \
    "$ROOT/demos/wire-to-code/rtl/w2c_top.v" $(sed -n "s|^file |$HZ/hdl/|p" "$HZ/hdl/hazard3.f") \
    "$D/dm/hazard3_dm.v" "$D/dtm/hazard3_jtag_dtm.v" "$D/dtm/hazard3_jtag_dtm_core.v" \
    "$D/cdc/hazard3_apb_async_bridge.v" "$D/cdc/hazard3_reset_sync.v" "$D/cdc/hazard3_sync_1bit.v" \
    "$HERE/harness.cpp" > "$B/verilator.log" 2>&1 &&
    make -C "$B/obj" -f Vw2c_top.mk -j "${JOBS:-2}" OPT_FAST="-O3 -march=native" OPT_GLOBAL="-O2" \
      >> "$B/verilator.log" 2>&1 || { tail -n 40 "$B/verilator.log"; exit 1; }
fi
