#!/usr/bin/env bash
# From Byte to Code in one FPGA (README.md). Results land in fpga/debugger/build/.
#   build.sh tools            the tools of fpga/acorn/build.sh, once
#   build.sh soc              Hazard3 at the commit of demos/jtag-gdb, and the microcontroller with 64 KiB
#   build.sh synth            the mapped design: build/top.json, build/cells.txt. Needs yosys
#   build.sh bit SEED MHZ     place, route and write build/debugger-MHZ-SEED.bit. The microcontroller gets half of MHZ
#   build.sh host [TARGET]    the program for the Raspberry Pi: pi/board-TARGET. Needs `zig` (pip install ziglang).
#                             TARGET is aarch64 (default) or armhf
#   build.sh sim              the same program on a Verilator model of all this: $DEBUGGER_SIM/board
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p build
ROOT=$(cd ../.. && pwd)
TOOLS=${ACORN_TOOLS:-$HOME/acorn-tools}
PART=xc7a200tfbg484-3
X=$TOOLS/openxc7
DB=$X/opt/nextpnr-xilinx/external/prjxray-db/artix7
OUT=${DEBUGGER_SIM:-$HOME/.cache/chameleon/debugger}
old() { local p=$1; shift; /lib64/ld-linux-x86-64.so.2 --library-path "$X/usr/lib/x86_64-linux-gnu:$X/lib/x86_64-linux-gnu:$X/usr/lib" "$X/usr/bin/$p" "$@"; }

HZ=${HAZARD3:-$PWD/build/hazard3}
D=$HZ/hdl/debug
soc() {
  local h2=$ROOT/demos/jtag-gdb/build.sh
  local url rev
  url=$(sed -n 's/^HAZARD3_URL=//p' "$h2") rev=$(sed -n 's/^HAZARD3_REV=//p' "$h2")
  [ -d "$HZ/.git" ] || git clone -q "$url" "$HZ"
  [ "$(git -C "$HZ" rev-parse HEAD)" = "$rev" ] || git -C "$HZ" checkout -q "$rev"
  FILES=("$ROOT/src/chameleon.v" "$ROOT/fpga/sram_ecp5.v" "$PWD/top.v" "$PWD/ram.v" "$ROOT/demos/jtag-gdb/rtl/hazard3_soc.v")
  while read -r f; do FILES+=("$HZ/hdl/$f"); done < <(sed -n 's|^file ||p' "$HZ/hdl/hazard3.f")
  FILES+=("$D/dm/hazard3_dm.v" "$D/dtm/hazard3_jtag_dtm.v" "$D/dtm/hazard3_jtag_dtm_core.v"
    "$D/cdc/hazard3_apb_async_bridge.v" "$D/cdc/hazard3_reset_sync.v" "$D/cdc/hazard3_sync_1bit.v")
}

case "${1:-}" in
  tools) ../acorn/build.sh tools ;;
  soc) soc; printf '%s\n' "${FILES[@]}" ;;
  synth)
    soc
    yosys -q -l build/synth.log -p "
      read_verilog -I$HZ/hdl ${FILES[*]}
      synth_xilinx -family xc7 -abc9 -flatten -top chameleon_debugger
      delete t:\$scopeinfo
      check -noinit
      tee -o build/cells.txt stat
      write_verilog -noattr build/netlist.v
      write_json build/top.json"
    grep -E "LUT[1-6]$|FD[A-Z]*$|RAMB|CARRY4|BUFG|BSCAN|RAM[0-9]" build/cells.txt ;;
  bit)
    seed=$2 mhz=$3 name=debugger-$3-$2
    yosys -q -p "read_json build/top.json; setparam -set CLKOUT0_DIVIDE $((1200 / mhz)) t:PLLE2_ADV; setparam -set CLKOUT1_DIVIDE $((2400 / mhz)) t:PLLE2_ADV; write_json build/$name.json"
    old nextpnr-xilinx --chipdb "$TOOLS/$PART.bin" --xdc debugger.xdc --json "build/$name.json" --freq "${FREQ:-75}" --seed "$seed" \
      --timing-allow-fail --fasm "build/$name.fasm" > "build/$name.log" 2>&1 || { tail -30 "build/$name.log"; exit 1; }
    grep "Max frequency" "build/$name.log" | tail -4 | tee "build/$name.txt"
    PYTHONHOME="$X/usr" PYTHONPATH="$X/usr/lib/python3/dist-packages:$X/lib/python3.8/site-packages:$X/opt/prjxray" \
      old python3.8 "$X/opt/prjxray/utils/fasm2frames.py" \
      --part $PART --db-root "$DB" "build/$name.fasm" > "build/$name.frames"
    old xc7frames2bit --part_file "$DB/$PART/part.yaml" --part_name $PART \
      --frm_file "build/$name.frames" --output_file "build/$name.bit"
    rm "build/$name.json" "build/$name.frames"
    sha256sum "build/$name.bit" ;;
  host)
    kind=${2:-aarch64}
    case "$kind" in aarch64) target=aarch64-linux-musl ;; armhf) target=arm-linux-musleabihf ;; *) exit 2 ;; esac
    "${PYTHON:-python3}" -m ziglang c++ -target $target -std=c++17 -O2 -static -s -pthread -o "pi/board-$kind" main.cpp
    ls -l "pi/board-$kind" ;;
  sim)
    soc
    mkdir -p "$OUT"
    # make cannot work in a folder with a space, so everything gets a copy there
    rm -rf "$OUT/v" && mkdir -p "$OUT/v" "$OUT/fpga/debugger" "$OUT/demos"
    cp "${FILES[@]}" sim/cells.v "$OUT/v/"
    cp main.cpp board.h witness.h "$OUT/fpga/debugger/"
    for d in real-bugs wrong-bytes breakpoints jtag-gdb; do mkdir -p "$OUT/demos/$d"; cp "$ROOT/demos/$d/"*.h "$OUT/demos/$d/"; done
    cp -r "$HZ/hdl" "$OUT/hdl"
    cd "$OUT"
    verilator --cc --exe --build -j "${JOBS:-4}" -O3 --x-initial 0 --x-assign 0 -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD \
      -Wno-MULTIDRIVEN --top-module board -Mdir obj -I"$OUT/hdl" -CFLAGS "-O2 -std=c++17 -DSIM" -LDFLAGS -pthread -o board \
      v/*.v fpga/debugger/main.cpp > log 2>&1 || { grep -E "rror" log | head -20; tail -5 log; exit 1; }
    ln -sf obj/board board
    echo "$OUT/board" ;;
  *) sed -n '2,11s/^# \?//p' "$0"; exit 2 ;;
esac
