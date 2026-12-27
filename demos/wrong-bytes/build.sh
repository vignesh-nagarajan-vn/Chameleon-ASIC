#!/usr/bin/env bash
# Builds the board, the programs and the replays into $B. Zephyr and Hazard3 are
# fetched once at the commits that ../wire-to-code and ../jtag-gdb pin, and are
# not in this repository (both Apache-2.0).
#
#   build.sh [replay]     only what the replay on this computer needs
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
B="${B:-$HERE/build}"
H2="$ROOT/demos/jtag-gdb"
W2C="$ROOT/demos/wire-to-code"
CROSS="${CROSS:-riscv64-unknown-elf-}"
mkdir -p "$B"

SENSORS=drivers/sensor
declare -A SOURCE=(     # case: the driver
  [ina219]=$SENSORS/ti/ina219/ina219.c
  [th02]=$SENSORS/th02/th02.c
  [ens210]=$SENSORS/ams/ens210/ens210.c
  [ens210-single]=$SENSORS/ams/ens210/ens210.c
  [bmp180]=$SENSORS/bosch/bmp180/bmp180.c
  [dht20]=$SENSORS/aosong/dht20/dht20.c
  [dht20-crc]=$SENSORS/aosong/dht20/dht20.c
  [max17262]=$SENSORS/maxim/max17262/max17262.c
  [pmsa003i]=$SENSORS/plantower/pmsa003i/pmsa003i.c
  [bq27z746]=drivers/fuel_gauge/bq27z746/bq27z746.c
  [pmsa003i-sum]=$SENSORS/plantower/pmsa003i/pmsa003i.c
  [pmsa003i-length]=$SENSORS/plantower/pmsa003i/pmsa003i.c
)

URL=$(sed -n 's/^ZEPHYR_URL=//p' "$W2C/build.sh")
REV=$(sed -n 's/^ZEPHYR_REV=\([0-9a-f]*\).*/\1/p' "$W2C/build.sh")
Z="${ZEPHYR:-$B/zephyr-src}"
if [ "$(git -C "$Z" rev-parse HEAD 2>/dev/null)" != "$REV" ]; then
  echo "build: fetching Zephyr's drivers"
  rm -rf "$Z"
  git init -q "$Z"
  git -C "$Z" sparse-checkout set --no-cone '/drivers/i2c/i2c_bitbang.*' /include/ /lib/libc/minimal/include/ \
    /subsys/crc/crc8_sw.c /LICENSE $(printf '/%s\n' "${SOURCE[@]}" | xargs -n1 dirname | sort -u | sed 's|$|/|')
  git -C "$Z" fetch -q --depth 1 --filter=blob:none "$URL" "$REV"
  git -C "$Z" -c remote.origin.url="$URL" checkout -q FETCH_HEAD
fi
[ -z "$(git -C "$Z" status --porcelain)" ] || { echo "build: $Z differs from Zephyr's commit" >&2; exit 1; }

prepare() {  # CASE: sets driver, device and flags
  driver="$Z/${SOURCE[$1]}" device="${1%%-*}"
  local settings="$HERE/cases/$1.h"
  if [ -f "$HERE/planted/$1.patch" ]; then
    mkdir -p "$B/planted/$1"
    cp "$driver" "$B/planted/$1/"
    patch -s "$B/planted/$1/$(basename "$driver")" "$HERE/planted/$1.patch"
    driver="$B/planted/$1/$(basename "$driver")" settings="$HERE/cases/$device.h"
  fi
  flags=(-include "$settings" -DDEVICE="\"$device\"" -I"$HERE" -I"$HERE/shim" -I"$W2C/zephyr/shim"
    -I"$Z/include" -I"$(dirname "$Z/${SOURCE[$1]}")" -DCONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC=60000000
    -DCONFIG_CRC -DCONFIG_LITTLE_ENDIAN -Werror=implicit-function-declaration -Wno-builtin-declaration-mismatch -ffile-prefix-map="$Z/=" -ffile-prefix-map="$HERE/=")
}

for c in ${CASES:-"${!SOURCE[@]}"}; do (
  prepare "$c"
  mkdir -p "$B/replay-$c"
  cd "$B/replay-$c"
  san=(-g -O1 -fsanitize=address,undefined -fno-sanitize-recover=bounds,object-size,null,pointer-overflow -DCONFIG_ARCH_POSIX)
  gcc "${san[@]}" "${flags[@]}" -c "$driver" "$Z/subsys/crc/crc8_sw.c" "$HERE/app.c" "$HERE/host.c"
  g++ "${san[@]}" -std=c++17 -DDEVICE="\"$device\"" -I"$HERE" "$HERE/replay.cpp" *.o -o "$B/replay-$c/replay"
) & done
for job in $(jobs -p); do wait "$job"; done
[ "${1:-}" = replay ] && exit

HZ="${HAZARD3:-$B/hazard3}"
HREV=$(sed -n 's/^HAZARD3_REV=//p' "$H2/build.sh")
[ -d "$HZ/.git" ] || git clone -q "$(sed -n 's/^HAZARD3_URL=//p' "$H2/build.sh")" "$HZ"
[ "$(git -C "$HZ" rev-parse HEAD)" = "$HREV" ] || git -C "$HZ" checkout -q "$HREV"
if [ ! -x "$B/obj/Vw2c_top" ] || [ -n "$(find "$HERE/harness.cpp" "$HERE/models.h" "$W2C/rtl" "$H2/link.h" \
    "$H2/rtl" "$ROOT/demos/breakpoints/devices.h" "$ROOT/src/chameleon.v" -newer "$B/obj/Vw2c_top")" ]; then
  echo "build: verilating the chip and the microcontroller"
  # The board of wire-to-code with four times the RAM, which the bench can read
  sed 's/WORDS(4096)/WORDS(16384)/' "$H2/rtl/hazard3_soc.v" > "$B/hazard3_soc.v"
  printf '`verilator_config\npublic_flat_rw -module "ahb_ram" -var "mem"\n' > "$B/open.vlt"
  D="$HZ/hdl/debug"
  verilator --cc --exe --build -j "$(nproc)" -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module w2c_top -Mdir "$B/obj" -I"$HZ/hdl" -CFLAGS "-O3" "$B/open.vlt" \
    "$ROOT/src/chameleon.v" "$H2/rtl/sram_macro.v" "$W2C/rtl/ahb_ram.v" "$B/hazard3_soc.v" \
    "$W2C/rtl/w2c_top.v" $(sed -n "s|^file |$HZ/hdl/|p" "$HZ/hdl/hazard3.f") \
    "$D/dm/hazard3_dm.v" "$D/dtm/hazard3_jtag_dtm.v" "$D/dtm/hazard3_jtag_dtm_core.v" \
    "$D/cdc/hazard3_apb_async_bridge.v" "$D/cdc/hazard3_reset_sync.v" "$D/cdc/hazard3_sync_1bit.v" \
    "$HERE/harness.cpp" > "$B/verilator.log" 2>&1 || { tail -n 40 "$B/verilator.log"; exit 1; }
fi

for c in ${CASES:-"${!SOURCE[@]}"}; do (
  prepare "$c"
  "${CROSS}gcc" -march=rv32imac_zicsr -mabi=ilp32 -Og -g -ffreestanding -fno-inline -nostdlib "${flags[@]}" \
    -I"$HERE/shim/libc" -I"$Z/lib/libc/minimal/include" -I"$Z/drivers/i2c" -DCONFIG_RISCV \
    -DCONFIG_I2C_GPIO_CLOCK_STRETCHING -DCONFIG_I2C_GPIO_CLOCK_STRETCHING_TIMEOUT_US=2000000 \
    -T "$HERE/link.ld" -Wl,--no-warn-rwx-segments "$W2C/fw/start.S" "$driver" "$Z/subsys/crc/crc8_sw.c" \
    "$Z/drivers/i2c/i2c_bitbang.c" "$HERE/app.c" "$HERE/target.c" -lgcc -o "$B/$c.elf"
  "${CROSS}objcopy" -O binary "$B/$c.elf" "$B/$c.bin"
) & done
for job in $(jobs -p); do wait "$job"; done
