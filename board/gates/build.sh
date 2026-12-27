#!/usr/bin/env bash
# The simulators of this folder, into board/build: gates (one chip made of gates), cover (512 at
# once) and rtl_pins (the Verilog of the chip, through Verilator).
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p board/build
g++ -O3 -o board/build/gates board/gates/sim.cpp
g++ -O3 -march=native -pthread -o board/build/cover board/gates/cover.cpp
verilator --cc --exe --build -O3 -CFLAGS -O2 -Wno-fatal -Wno-lint --x-initial unique --prefix Vtop \
  --top-module tt_um_vignesh_nagarajan_vn_chameleon -Mdir board/build/rtl -o ../rtl_pins \
  src/chameleon.v demos/jtag-gdb/rtl/sram_macro.v ../../gates/rtl.cpp > board/build/rtl.log 2>&1 \
  || { tail -20 board/build/rtl.log; exit 1; }
