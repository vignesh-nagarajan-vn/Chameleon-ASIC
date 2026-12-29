#!/usr/bin/env bash
# The Acorn build of the chip. Needs yosys (the OSS CAD Suite has it). Results land in fpga/acorn/build/.
#   build.sh tools             once: openXC7's nextpnr-xilinx and the data of the xc7a200t, in ~/acorn-tools.
#                              Needs pypy3, unsquashfs, 8 GB of memory and 10 minutes
#   build.sh synth [flash]     the mapped design: build/top.json, build/cells.txt. With `flash`, the build that
#                              has the flash memory of the card on pins of the chip
#   build.sh bit SEED MHZ      place, route and write build/chameleon-MHZ-SEED.bit. MHZ is 30, 40, 50 or 60.
#                              Only the divider of the PLL differs between them, so the placement is the same
#   build.sh host              the program for the Raspberry Pi: build/chamhost (needs `zig`, pip install ziglang)
#   build.sh sim               the same host program on a Verilator model of all this: ~/.cache/chameleon/acorn/sim
#                              (FLASH=1 for the other build)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p build
TOOLS=${ACORN_TOOLS:-$HOME/acorn-tools}
SNAP=https://github.com/openXC7/openXC7-snap/releases/download/0.8.2/openxc7_0.8.2_amd64.snap
SHA=6b2e07ce99ef33d3a4e41e2fd2eb916f26bb0ece34a97216ed840a0032e98587
PART=xc7a200tfbg484-3
X=$TOOLS/openxc7
DB=$X/opt/nextpnr-xilinx/external/prjxray-db/artix7
# The programs were built for an older system, whose libraries come with them.
old() { local p=$1; shift; /lib64/ld-linux-x86-64.so.2 --library-path "$X/usr/lib/x86_64-linux-gnu:$X/lib/x86_64-linux-gnu:$X/usr/lib" "$X/usr/bin/$p" "$@"; }

case "${1:-}" in
  tools)
    mkdir -p "$TOOLS"
    curl -fsSL --retry 3 -o "$TOOLS/openxc7.snap" "$SNAP"
    echo "$SHA  $TOOLS/openxc7.snap" | sha256sum -c
    unsquashfs -q -n -d "$X" "$TOOLS/openxc7.snap" > /dev/null
    rm "$TOOLS/openxc7.snap"
    pypy3 "$X/opt/nextpnr-xilinx/python/bbaexport.py" --device $PART --bba "$TOOLS/a200t.bba" > /dev/null
    old bbasm -l "$TOOLS/a200t.bba" "$TOOLS/$PART.bin"
    rm "$TOOLS/a200t.bba"
    ls -l "$TOOLS" ;;
  synth)
    yosys -q -l build/synth.log -p "
      read_verilog ${2:+-DFLASH} ../../src/chameleon.v ../sram_ecp5.v top.v
      synth_xilinx -family xc7 -abc9 -flatten -top chameleon_acorn
      delete t:\$scopeinfo
      check -noinit
      tee -o build/cells.txt stat
      write_verilog -noattr build/netlist.v
      write_json build/top.json"
    grep -E "LUT[1-6]$|FD[A-Z]*$|RAMB|CARRY4|BUFG|BSCAN" build/cells.txt ;;
  bit)
    seed=$2 mhz=$3 name=chameleon-$3-$2
    cp acorn.xdc build/pins.xdc
    if grep -q '"f_miso"' build/top.json; then cat flash.xdc >> build/pins.xdc; fi
    yosys -q -p "read_json build/top.json; setparam -set CLKOUT0_DIVIDE $((1200 / mhz)) t:PLLE2_ADV; write_json build/$name.json"
    old nextpnr-xilinx --chipdb "$TOOLS/$PART.bin" --xdc build/pins.xdc --json "build/$name.json" --freq 75 --seed "$seed" \
      --timing-allow-fail --fasm "build/$name.fasm" > "build/$name.log" 2>&1 || { tail -30 "build/$name.log"; exit 1; }
    grep "Max frequency" "build/$name.log" | tail -3 | tee "build/$name.txt"
    PYTHONHOME="$X/usr" PYTHONPATH="$X/usr/lib/python3/dist-packages:$X/lib/python3.8/site-packages:$X/opt/prjxray" \
      old python3.8 "$X/opt/prjxray/utils/fasm2frames.py" \
      --part $PART --db-root "$DB" "build/$name.fasm" > "build/$name.frames"
    old xc7frames2bit --part_file "$DB/$PART/part.yaml" --part_name $PART \
      --frm_file "build/$name.frames" --output_file "build/$name.bit"
    rm "build/$name.json" "build/$name.frames"
    sha256sum "build/$name.bit" ;;
  host)
    python3 -m ziglang cc -target arm-linux-musleabihf -O2 -static -s -o build/chamhost host.c
    ls -l build/chamhost ;;
  sim)
    out=${ACORN_SIM:-$HOME/.cache/chameleon/acorn}  # make cannot work in a folder with a space
    mkdir -p "$out"
    cp sim/sim.cpp sim/cells.v top.v ../sram_ecp5.v ../../src/chameleon.v "$out/"
    gcc -O2 -DSIM -c host.c -o "$out/host.o"
    cd "$out"
    verilator --cc --exe --build -j 4 -O3 --x-initial 0 --x-assign 0 -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD \
      -Wno-MULTIDRIVEN --top-module board -Mdir . -CFLAGS "-O2" -o sim ${DEPTH:+-DDEPTH=$DEPTH} ${FLASH:+-DFLASH} \
      cells.v top.v sram_ecp5.v chameleon.v sim.cpp host.o > log 2>&1 || { tail -20 log; exit 1; }
    echo "$out/sim" ;;
  *) sed -n '2,12s/^# \?//p' "$0"; exit 2 ;;
esac
