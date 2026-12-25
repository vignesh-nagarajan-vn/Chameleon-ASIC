#!/usr/bin/env bash
# Builds the board and the two versions of the thermostat into $B.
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
    "$ROOT/src/chameleon.v" "$H2/rtl/sram_macro.v" "$H2/rtl/ahb_ram.v" "$H2/rtl/hazard3_soc.v" \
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
