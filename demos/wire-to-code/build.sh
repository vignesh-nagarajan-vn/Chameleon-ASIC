#!/usr/bin/env bash
# Builds the board and the programs into $B. Zephyr's I2C driver and headers are
# fetched once at a fixed commit (Apache-2.0) and are not in this repository.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
B="${B:-$HERE/build}"
H2="$ROOT/demos/jtag-gdb"
CROSS="${CROSS:-riscv64-unknown-elf-}"
mkdir -p "$B"

HZ="${HAZARD3:-$B/hazard3}"
REV=$(sed -n 's/^HAZARD3_REV=//p' "$H2/build.sh")
[ -d "$HZ/.git" ] || git clone -q "$(sed -n 's/^HAZARD3_URL=//p' "$H2/build.sh")" "$HZ"
[ "$(git -C "$HZ" rev-parse HEAD)" = "$REV" ] || git -C "$HZ" checkout -q "$REV"

if [ ! -x "$B/obj/Vw2c_top" ] || [ -n "$(find "$HERE/harness.cpp" "$HERE/rtl" "$H2/link.h" "$H2/rtl" \
    "$ROOT/demos/breakpoints/devices.h" "$ROOT/src/chameleon.v" -newer "$B/obj/Vw2c_top")" ]; then
  echo "build: verilating the chip and the microcontroller"
  D="$HZ/hdl/debug"
  verilator --cc --exe --build -j "$(nproc)" -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module w2c_top -Mdir "$B/obj" -I"$HZ/hdl" -CFLAGS "-O3" \
    "$ROOT/src/chameleon.v" "$H2/rtl/sram_macro.v" "$HERE/rtl/ahb_ram.v" "$H2/rtl/hazard3_soc.v" \
    "$HERE/rtl/w2c_top.v" $(sed -n "s|^file |$HZ/hdl/|p" "$HZ/hdl/hazard3.f") \
    "$D/dm/hazard3_dm.v" "$D/dtm/hazard3_jtag_dtm.v" "$D/dtm/hazard3_jtag_dtm_core.v" \
    "$D/cdc/hazard3_apb_async_bridge.v" "$D/cdc/hazard3_reset_sync.v" "$D/cdc/hazard3_sync_1bit.v" \
    "$HERE/harness.cpp" > "$B/verilator.log" 2>&1 || { tail -n 40 "$B/verilator.log"; exit 1; }
fi

for v in thermostat fixed; do
  # In the source folder, so that GDB's paths are the plain file names
  (cd "$HERE/fw" && "${CROSS}gcc" -march=rv32imc_zicsr -mabi=ilp32 -Og -g -ffreestanding -nostdlib \
    -fno-inline $([ $v = fixed ] && echo -DFIXED) -T link.ld -Wl,--no-warn-rwx-segments \
    start.S thermostat.c i2c.c -o "$B/$v.elf")
done

# The same story on a driver that nobody wrote for this project. Zephyr's files
# keep their own names in the debug information.
ZEPHYR_URL=https://github.com/zephyrproject-rtos/zephyr.git
ZEPHYR_REV=4e66dbffab0d56bca34990519c5d1cdcc98dcf36         # v4.5.1
Z="$B/zephyr-src"
if [ "$(git -C "$Z" rev-parse HEAD 2>/dev/null)" != "$ZEPHYR_REV" ]; then
  echo "build: fetching Zephyr's I2C driver"
  rm -rf "$Z"
  git init -q "$Z"
  git -C "$Z" sparse-checkout set --no-cone '/drivers/i2c/i2c_bitbang.*' '/include/zephyr/*.h' \
    '/include/zephyr/drivers/i2c.h' /include/zephyr/{sys,toolchain}/ /lib/libc/minimal/include/ /LICENSE
  git -C "$Z" fetch -q --depth 1 --filter=blob:none "$ZEPHYR_URL" "$ZEPHYR_REV"
  git -C "$Z" -c remote.origin.url="$ZEPHYR_URL" checkout -q FETCH_HEAD
fi
if [ -n "$(git -C "$Z" status --porcelain)" ]; then
  echo "build: $Z differs from Zephyr's commit" >&2
  exit 1
fi
for v in zephyr zephyr-fixed; do
  (cd "$HERE/zephyr" && "${CROSS}gcc" -march=rv32imc_zicsr -mabi=ilp32 -Og -g -ffreestanding -nostdlib \
    -Ishim -I"$Z/include" -I"$Z/lib/libc/minimal/include" -I"$Z/drivers/i2c" -ffile-prefix-map="$Z/=" \
    -DCONFIG_RISCV -DCONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC=60000000 \
    -DCONFIG_I2C_GPIO_CLOCK_STRETCHING -DCONFIG_I2C_GPIO_CLOCK_STRETCHING_TIMEOUT_US="${STRETCH_US:-2000000}" \
    $([ $v = zephyr-fixed ] && echo -DFIXED) -T ../fw/link.ld -Wl,--no-warn-rwx-segments -Wl,--wrap=main \
    ../fw/start.S thermostat.c shim/board.c "$Z/drivers/i2c/i2c_bitbang.c" -o "$B/$v.elf")
done
