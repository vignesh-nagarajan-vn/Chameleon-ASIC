#!/usr/bin/env bash
# Builds the board with the devices of this folder, and the program of each case, into $B.
# Processor, compiler, options and the bit-banged I2C are the ones of ../author/exam.
#   CASES="relays panel" build.sh      only these
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${HERE%/demos/needed}"
B="${B:-$HERE/build}"
EXAM="$ROOT/demos/author/exam"
E="${EXAM_BUILD:-$EXAM/build}"
H2="$ROOT/demos/jtag-gdb" W2C="$ROOT/demos/wire-to-code" WRONG="$ROOT/demos/wrong-bytes" FIRST="$ROOT/demos/real-bugs"
CROSS="${CROSS:-riscv64-unknown-elf-}"
mkdir -p "$B"
# Hazard3, Zephyr's headers and the two generated files come from there, with one small program
[ -x "$E/obj/Vw2c_top" ] || B="$E" CASES=lp5012 bash "$EXAM/build.sh"
if [ ! -x "$B/obj/Vw2c_top" ] || [ "$HERE/devices.h" -nt "$B/obj/Vw2c_top" ]; then
  echo "build: the board"
  sed -e 's|"models.h"|"devices.h"|' -e 's|"../jtag-gdb/link.h"|"link.h"|' "$WRONG/harness.cpp" > "$B/harness.cpp"
  HZ="${HAZARD3:-$E/hazard3}" D="${HAZARD3:-$E/hazard3}/hdl/debug"
  verilator --cc --exe --build -j 2 -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module w2c_top -Mdir "$B/obj" -I"$HZ/hdl" -CFLAGS "-O3 -I$HERE -I$H2" "$E/open.vlt" \
    "$ROOT/src/chameleon.v" "$H2/rtl/sram_macro.v" "$W2C/rtl/ahb_ram.v" "$E/hazard3_soc.v" \
    "$W2C/rtl/w2c_top.v" $(sed -n "s|^file |$HZ/hdl/|p" "$HZ/hdl/hazard3.f") \
    "$D/dm/hazard3_dm.v" "$D/dtm/hazard3_jtag_dtm.v" "$D/dtm/hazard3_jtag_dtm_core.v" \
    "$D/cdc/hazard3_apb_async_bridge.v" "$D/cdc/hazard3_reset_sync.v" "$D/cdc/hazard3_sync_1bit.v" \
    "$B/harness.cpp" > "$B/verilator.log" 2>&1 || { tail -n 40 "$B/verilator.log"; exit 1; }
fi
CC=("${CROSS}gcc" -march=rv32imac_zicsr -mabi=ilp32 -Og -g -ffreestanding -fno-inline -ffunction-sections -fdata-sections
  -nostdlib -std=gnu17 -Werror=implicit-function-declaration -Wno-builtin-declaration-mismatch)
Z="$E/zephyr-src"
ZEPHYR=(-I"$FIRST" -I"$EXAM/shim" -I"$FIRST/shim" -I"$E/generated" -I"$W2C/zephyr/shim" -I"$Z/include" -I"$WRONG/shim/libc"
  -I"$Z/lib/libc/minimal/include" -I"$Z/drivers/i2c"
  -DCONFIG_RISCV -DCONFIG_LITTLE_ENDIAN -DCONFIG_ATOMIC_OPERATIONS_BUILTIN -DCONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC=60000000
  -DCONFIG_SYS_CLOCK_TICKS_PER_SEC=1000000 -DCONFIG_SYS_CLOCK_MAX_TIMEOUT_DAYS=365 -DCONFIG_TIMEOUT_64BIT
  -DCONFIG_I2C_GPIO_CLOCK_STRETCHING -DCONFIG_I2C_GPIO_CLOCK_STRETCHING_TIMEOUT_US=2000000)
python3 "$HERE/fetch.py" "$B"
for c in ${CASES:-$(ls "$HERE/cases")}; do
  # The source as the readers get it: one folder, src/, and no other name in the debug information
  s="$B/$c/src"
  rm -rf "$s" && mkdir -p "$s"
  cp "$HERE"/common/* "$HERE/cases/$c"/* "$s/"
  # The last rule that fits wins
  map=(-ffile-prefix-map="$ROOT/=board/" -ffile-prefix-map="$FIRST/shim/=zephyr/shim/" -ffile-prefix-map="$EXAM/shim/=zephyr/shim/"
    -ffile-prefix-map="$W2C/=board/" -ffile-prefix-map="$WRONG/=board/" -ffile-prefix-map="$HERE/=board/" -ffile-prefix-map="$E/generated/=zephyr/generated/"
    -ffile-prefix-map="$Z/=zephyr/" -ffile-prefix-map="$B/$c/=")
  more=()
  if [ "$c" = lights ]; then
    mkdir -p "$s/drivers/led" && cp "$B/src/lights/before/drivers/led/lp50xx.c" "$s/drivers/led/"
    more=("$s/drivers/led/lp50xx.c")
    map+=(-include "$s/devicetree.h")
  fi
  (cd "$s" && "${CC[@]}" "${map[@]}" "${ZEPHYR[@]}" -I"$s" -T "$HERE/link.ld" -Wl,--no-warn-rwx-segments,--gc-sections \
    "$W2C/fw/start.S" "$s"/*.c "${more[@]}" "$HERE/target.c" "$Z/drivers/i2c/i2c_bitbang.c" -lgcc -o "$B/$c/program.elf")
done
