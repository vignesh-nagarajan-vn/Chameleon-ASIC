#!/usr/bin/env bash
# The FPGA build of the chip, step by step. Needs yosys, nextpnr-ecp5 and ecppack
# (the OSS CAD Suite has all three). Everything lands in fpga/build/.
#   fpga/build.sh synth              the mapped design: build/top.json and build/netlist.v
#   fpga/build.sh prove              the block RAM behaves like the SRAM macro, and a planted fault does not
#   fpga/build.sh place SEED [MHZ]   place and route: build/seedSEED-MHZ.{json,log,config}. MHZ 60 or 30
#   fpga/build.sh bit SEED           build/chameleon.bit, for 30 MHz
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p build

case "${1:-}" in
  synth)
    # -nowidelut: fewer lookup tables at the same speed (README.md, "Speed").
    yosys -q -l build/synth.log -p "
      read_verilog ../src/chameleon.v sram_ecp5.v top.v
      synth_ecp5 -nowidelut -top chameleon_ulx3s -run begin:check
      hierarchy -check; check -noinit -assert
      tee -o build/cells.txt stat
      write_verilog -noattr build/netlist.v
      blackbox =A:whitebox
      write_json build/top.json
      setparam -set CLKFB_DIV 6 -set CLKOP_DIV 20 -set CLKOP_CPHASE 9 t:EHXPLLL
      write_json build/top30.json"
    grep -E "LUT4|TRELLIS_FF|DP16KD|CCU2C" build/cells.txt ;;
  prove)
    yosys -q -l build/prove.log sram.ys
    grep -E "proven" build/prove.log
    # The same with one thing wrong: a word that is written and read at once comes out old.
    sed 's/dout <= A_WEN ? A_DIN : mem\[A_ADDR\]/dout <= mem[A_ADDR]/' sram_ecp5.v > build/wrong.v
    ! cmp -s sram_ecp5.v build/wrong.v
    sed 's#sram_ecp5.v#build/wrong.v#' sram.ys > build/wrong.ys
    if yosys -q -l build/wrong.log build/wrong.ys 2> /dev/null; then echo "the proof misses a planted fault"; exit 1; fi
    grep -q "Found 64 unproven" build/wrong.log
    echo "The planted fault is found." ;;
  place)
    mhz=${3:-60}; json=build/top.json; [ "$mhz" = 30 ] && json=build/top30.json
    nextpnr-ecp5 --85k --package CABGA381 --speed 6 --json $json --lpf ulx3s.lpf --seed "$2" --timing-allow-fail \
      --report "build/seed$2-$mhz.json" --log "build/seed$2-$mhz.log" --textcfg "build/seed$2-$mhz.config" -q 2> /dev/null
    echo "seed $2, asked for $mhz MHz: $(grep "Max frequency" "build/seed$2-$mhz.log" | tail -1 | grep -o "[0-9.]* MHz (.*")" ;;
  bit)
    ./build.sh place "$2" 30 | tee build/bit.txt
    grep -q PASS build/bit.txt
    ecppack --compress "build/seed$2-30.config" build/chameleon.bit
    ls -l build/chameleon.bit ;;
  *) sed -n '2,8s/^# \?//p' "$0"; exit 2 ;;
esac
