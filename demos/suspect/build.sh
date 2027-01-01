#!/usr/bin/env bash
# Builds what demos/suspect needs, into build/ or $B. Nothing of the other demos changes.
#
#   build.sh board       the board: the one of ../real-bugs, with the devices of devices.h
#   build.sh readings    the programs of ../wrong-bytes: unchanged drivers that read a sensor
#   build.sh bus         the programs of bus.toml and planted.c
#   build.sh             all three
#
# The 20 bugs are built by ../real-bugs/build.sh. Its folder is $BUGS (../real-bugs/build).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${HERE%/demos/suspect}"
B="${B:-$HERE/build}"
BUGS="${BUGS:-$ROOT/demos/real-bugs/build}"
REAL="$ROOT/demos/real-bugs" WRONG="$ROOT/demos/wrong-bytes" W2C="$ROOT/demos/wire-to-code" H2="$ROOT/demos/jtag-gdb"
CROSS="${CROSS:-riscv64-unknown-elf-}"
PYTHON="${PYTHON:-python3}"
mkdir -p "$B"
WHAT="${*:-board readings bus}"

board() {
  [ -d "$BUGS/zephyr-src/drivers" ] && [ -d "$BUGS/hazard3" ] && [ -f "$BUGS/harness.cpp" ] || CASES=pcf8563 B="$BUGS" bash "$REAL/build.sh"
  [ -x "$B/obj/Vw2c_top" ] && [ -z "$(find "$HERE/devices.h" "$HERE/busy.h" "$REAL/devices.h" "$ROOT/demos/author/exam/devices.h" "$WRONG/models.h" -newer "$B/obj/Vw2c_top")" ] && return
  echo "build: the board"
  sed -e 's|"../breakpoints/devices.h"|"breakpoints/devices.h"|' -e 's|void start() { left = 1,|void start() { left = polls(),|' \
    -e 's|int count = -1;|int count = first(-1);|' -e 's|int count = 0;|int count = first(0);|' -e 's|ptr = 0, count = 0;|ptr = 0, count = first(0);|' \
    -e 's|  using Device::Device;|  using Device::Device;\n  virtual void tick() {}|' "$WRONG/models.h" > "$B/models.h"
  sed 's|"../wrong-bytes/models.h"|"models.h"|' "$REAL/devices.h" > "$B/table.h"
  sed -e '/^#pragma once/d' -e '/^#include/d' "$ROOT/demos/author/exam/devices.h" > "$B/table2.h"
  sed -e 's|"devices.h"|"suspect/devices.h"|' -e 's|  device->clock(|  device->tick();\n  device->clock(|' -e 's|make_device(name)|make_any(name)|' \
    "$BUGS/harness.cpp" > "$B/harness.cpp"
  local HZ="$BUGS/hazard3" D="$BUGS/hazard3/hdl/debug"
  verilator --cc --exe --build -j 2 -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module w2c_top -Mdir "$B/obj" -I"$HZ/hdl" -CFLAGS "-O3 -I$B -I$ROOT/demos -I$HERE -I$H2" "$BUGS/open.vlt" \
    "$ROOT/src/chameleon.v" "$H2/rtl/sram_macro.v" "$W2C/rtl/ahb_ram.v" "$BUGS/hazard3_soc.v" \
    "$W2C/rtl/w2c_top.v" $(sed -n "s|^file |$HZ/hdl/|p" "$HZ/hdl/hazard3.f") \
    "$D/dm/hazard3_dm.v" "$D/dtm/hazard3_jtag_dtm.v" "$D/dtm/hazard3_jtag_dtm_core.v" \
    "$D/cdc/hazard3_apb_async_bridge.v" "$D/cdc/hazard3_reset_sync.v" "$D/cdc/hazard3_sync_1bit.v" \
    "$B/harness.cpp" > "$B/verilator.log" 2>&1 || { tail -n 40 "$B/verilator.log"; exit 1; }
}

Z="$BUGS/zephyr-src"
CC=("${CROSS}gcc" -march=rv32imac_zicsr -mabi=ilp32 -Og -g -ffreestanding -fno-inline -ffunction-sections -fdata-sections -nostdlib
  -std=gnu17 -Werror=implicit-function-declaration -Wno-builtin-declaration-mismatch -ffile-prefix-map="$ROOT/=" -ffile-prefix-map="$Z/="
  -T "$WRONG/link.ld" -Wl,--no-warn-rwx-segments,--gc-sections)
ZEPHYR=(-I"$HERE/bus/shim" -I"$REAL" -I"$REAL/shim" -I"$BUGS/generated" -I"$W2C/zephyr/shim" -I"$Z/include" -I"$WRONG/shim/libc"
  -I"$Z/lib/libc/minimal/include" -I"$Z/drivers/i2c"
  -DCONFIG_RISCV -DCONFIG_LITTLE_ENDIAN -DCONFIG_ATOMIC_OPERATIONS_BUILTIN -DCONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC=60000000
  -DCONFIG_SYS_CLOCK_TICKS_PER_SEC=1000000 -DCONFIG_SYS_CLOCK_MAX_TIMEOUT_DAYS=365 -DCONFIG_TIMEOUT_64BIT
  -DCONFIG_I2C_GPIO_CLOCK_STRETCHING -DCONFIG_I2C_GPIO_CLOCK_STRETCHING_TIMEOUT_US=2000000)

readings() {    # with the Makefile of that demo, its own Zephyr, and no board
  mkdir -p "$B/readings/obj"
  ln -sfn "$BUGS/hazard3" "$B/readings/hazard3"
  touch "$B/readings/obj/Vw2c_top"; chmod +x "$B/readings/obj/Vw2c_top"         # so that it builds no second board
  CASES="${READINGS:-ina219 th02 ens210 bmp180 dht20 max17262 pmsa003i bq27z746}" B="$B/readings" bash "$WRONG/build.sh"
}

bus() {
  "$PYTHON" - "$REAL" "$HERE/bus.lock" "$B" <<'PY'
import pathlib, sys
sys.path.insert(0, sys.argv[1])
import fetch
rows = pathlib.Path(sys.argv[2]).read_text().splitlines()
for row in rows:
    fetch.get((row, pathlib.Path(sys.argv[3]), {row.split()[0]: fetch.REPOSITORY['zephyr']}))
print('build: %d files, as in bus.lock' % len(rows))
PY
  local name side path rest
  while read -r name side _ _ path; do
    [[ "$path" = *.c ]] || continue
    local tree="$B/src/$name/$side"
    "${CC[@]}" "${ZEPHYR[@]}" -ffile-prefix-map="$tree/=" -include "$HERE/bus/$name.h" -I"$(dirname "$tree/$path")" \
      "$W2C/fw/start.S" "$tree/$path" "$HERE/bus/$name.c" "$REAL/board.c" "$HERE/target.c" "$Z/drivers/i2c/i2c_bitbang.c" \
      -lgcc -o "$B/$name-$side.elf"
  done < "$HERE/bus.lock"
  for fault in 0 1 2 3 4; do
    "${CC[@]}" -DFAULT=$fault "$W2C/fw/start.S" "$HERE/planted.c" -lgcc -o "$B/planted-$fault.elf"
  done
}

for w in $WHAT; do "$w"; done
