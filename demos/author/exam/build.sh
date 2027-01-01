#!/usr/bin/env bash
# Builds the board and, for each bug, the program with the driver before and after the
# fix, into $B: NAME-before.elf and NAME-after.elf. The processor, the compiler and its
# options, the I2C driver, the start and the memory are those of ../../real-bugs/build.sh.
#
#   CASES="ds1307 lp5012" build.sh      only these
#   JOBS=2 build.sh                     how many at once
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${HERE%/demos/author/exam}"
B="${B:-$HERE/build}"
FIRST="$ROOT/demos/real-bugs"
H2="$ROOT/demos/jtag-gdb"
W2C="$ROOT/demos/wire-to-code"
WRONG="$ROOT/demos/wrong-bytes"
CROSS="${CROSS:-riscv64-unknown-elf-}"
PYTHON="${PYTHON:-python3}"
JOBS="${JOBS:-2}"
mkdir -p "$B"

# Files of a driver besides the one that the fix changed
declare -A MORE=(
  [adxl345]=adxl345_trigger.c [rv3028]=rtc_utils.c [lsm6dsl]=lsm6dsl_i2c.c [bmi08x_gyro]=bmi08x.c
)

"$PYTHON" "$HERE/fetch.py" "$B" ${CASES:-}
URL=https://github.com/zephyrproject-rtos/zephyr.git
REV=$(sed -n 's/^REV=\([0-9a-f]*\).*/\1/p' "$FIRST/build.sh")
Z="$B/zephyr-src"
if [ "$(git -C "$Z" rev-parse HEAD 2>/dev/null)" != "$REV" ]; then
  echo "build: fetching Zephyr's headers"
  rm -rf "$Z"
  git init -q "$Z"
  git -C "$Z" sparse-checkout set --no-cone '/drivers/i2c/i2c_bitbang.*' /include/ \
    /lib/libc/minimal/include/ /LICENSE
  git -C "$Z" fetch -q --depth 1 --filter=blob:none "$URL" "$REV"
  git -C "$Z" -c remote.origin.url="$URL" checkout -q FETCH_HEAD
fi
[ -z "$(git -C "$Z" status --porcelain)" ] || { echo "build: $Z differs from Zephyr's commit" >&2; exit 1; }
"$PYTHON" "$FIRST/syscalls.py" "$Z/include" "$B/generated/zephyr/syscalls"

# The board of ../../real-bugs, with the devices of this folder
HZ="${HAZARD3:-$B/hazard3}"
HREV=$(sed -n 's/^HAZARD3_REV=//p' "$H2/build.sh")
[ -d "$HZ/.git" ] || git clone -q "$(sed -n 's/^HAZARD3_URL=//p' "$H2/build.sh")" "$HZ"
[ "$(git -C "$HZ" rev-parse HEAD)" = "$HREV" ] || git -C "$HZ" checkout -q "$HREV"
if [ ! -x "$B/obj/Vw2c_top" ] || [ -n "$(find "$HERE/devices.h" "$WRONG/harness.cpp" "$WRONG/models.h" "$W2C/rtl" \
    "$H2/link.h" "$H2/rtl" "$ROOT/demos/breakpoints/devices.h" "$ROOT/src/chameleon.v" -newer "$B/obj/Vw2c_top")" ]; then
  echo "build: verilating the chip and the microcontroller"
  sed 's/WORDS(4096)/WORDS(16384)/' "$H2/rtl/hazard3_soc.v" > "$B/hazard3_soc.v"
  sed -e 's|"models.h"|"devices.h"|' -e 's|"../jtag-gdb/link.h"|"link.h"|' "$WRONG/harness.cpp" > "$B/harness.cpp"
  printf '`verilator_config\npublic_flat_rw -module "ahb_ram" -var "mem"\n' > "$B/open.vlt"
  D="$HZ/hdl/debug"
  verilator --cc --exe --build -j "$JOBS" -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module w2c_top -Mdir "$B/obj" -I"$HZ/hdl" -CFLAGS "-O3 -I$HERE -I$H2" "$B/open.vlt" \
    "$ROOT/src/chameleon.v" "$H2/rtl/sram_macro.v" "$W2C/rtl/ahb_ram.v" "$B/hazard3_soc.v" \
    "$W2C/rtl/w2c_top.v" $(sed -n "s|^file |$HZ/hdl/|p" "$HZ/hdl/hazard3.f") \
    "$D/dm/hazard3_dm.v" "$D/dtm/hazard3_jtag_dtm.v" "$D/dtm/hazard3_jtag_dtm_core.v" \
    "$D/cdc/hazard3_apb_async_bridge.v" "$D/cdc/hazard3_reset_sync.v" "$D/cdc/hazard3_sync_1bit.v" \
    "$B/harness.cpp" > "$B/verilator.log" 2>&1 || { tail -n 40 "$B/verilator.log"; exit 1; }
fi

CC=("${CROSS}gcc" -march=rv32imac_zicsr -mabi=ilp32 -Og -g -ffreestanding -fno-inline -ffunction-sections -fdata-sections
  -nostdlib -std=gnu17 -Werror=implicit-function-declaration -Wno-builtin-declaration-mismatch
  -Wno-error=incompatible-pointer-types -Wno-error=int-conversion)   # GCC 14 and newer stop at these
ZEPHYR=(-I"$FIRST" -I"$HERE/shim" -I"$FIRST/shim" -I"$B/generated" -I"$W2C/zephyr/shim" -I"$Z/include" -I"$WRONG/shim/libc"
  -I"$Z/lib/libc/minimal/include" -I"$Z/drivers/i2c"
  -DCONFIG_RISCV -DCONFIG_LITTLE_ENDIAN -DCONFIG_ATOMIC_OPERATIONS_BUILTIN -DCONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC=60000000
  -DCONFIG_SYS_CLOCK_TICKS_PER_SEC=1000000 -DCONFIG_SYS_CLOCK_MAX_TIMEOUT_DAYS=365 -DCONFIG_TIMEOUT_64BIT
  -DCONFIG_I2C_GPIO_CLOCK_STRETCHING -DCONFIG_I2C_GPIO_CLOCK_STRETCHING_TIMEOUT_US=2000000)

program() {     # NAME before|after
  local tree="$B/src/$1/$2" path driver files=() o="$B/$1-$2.o" other=()
  path=$(sed -n "/^name = \"$1\"/,/^file/s/^file = \"\(.*\)\"/\1/p" "$HERE/bugs.toml")
  driver="$tree/$path"
  for f in ${MORE[$1]:-}; do files+=("$(dirname "$driver")/$f"); done
  # The driver keeps its own path in the debug information. The last rule that fits wins
  local here=(-ffile-prefix-map="$ROOT/=" -ffile-prefix-map="$B/generated/=generated/" -ffile-prefix-map="$Z/="
    -ffile-prefix-map="$tree/=" -include "$HERE/cases/$1.h")
  case "$1" in
    nx_*) other=(-I"$HERE/shim-nuttx" -I"$tree/include")
      files+=("$tree"/drivers/i2c/*.c "$HERE/shim-nuttx/nuttx.c") ;;
    esp_*) other=(-I"$HERE/shim-esp")
      files+=("$HERE/shim-esp/esp.c") ;;
  esac
  files=("$driver" "${files[@]}" "$HERE/cases/$1.c")
  if [ ${#other[@]} -gt 0 ]; then       # the names of two systems do not meet in one file
    rm -rf "$o"
    mkdir -p "$o"
    for f in "${files[@]}"; do
      "${CC[@]}" "${here[@]}" "${other[@]}" -I"$(dirname "$driver")" -I"$HERE" -I"$FIRST" -isystem "$HERE/shim-libc" \
        -c "$f" -o "$o/$(basename "$(dirname "$f")")-$(basename "$f" .c).o"
    done
    "${CC[@]}" "${here[@]}" "${ZEPHYR[@]}" -I"$HERE" -c "$HERE/bridge.c" -o "$o/bridge.o"
    files=("$o"/*.o)
  fi
  "${CC[@]}" "${here[@]}" "${ZEPHYR[@]}" -I"$(dirname "$driver")" \
    -T "$WRONG/link.ld" -Wl,--no-warn-rwx-segments,--gc-sections "$W2C/fw/start.S" "${files[@]}" \
    "$FIRST/board.c" "$HERE/libc.c" "$WRONG/target.c" "$Z/drivers/i2c/i2c_bitbang.c" -lgcc -o "$B/$1-$2.elf"
}

failed=0
for c in ${CASES:-$(cd "$HERE/cases" && ls *.c | sed 's/\.c$//')}; do
  for side in before after; do
    while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do wait -n || failed=1; done
    program "$c" "$side" &
  done
done
while [ -n "$(jobs -p)" ]; do wait -n || failed=1; done
exit $failed
