#!/bin/bash
# The simulated board with a controller on its wires, and the stand-in for /dev/i2c-3: build.sh OUT
# About a minute. Needs Verilator.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")"
out=$1; mkdir -p "$out"
acorn=../..
cp sim.cpp public.vlt $acorn/sim/cells.v $acorn/top.v $acorn/../sram_ecp5.v $acorn/../../src/chameleon.v "$out/"
gcc -O2 -DSIM -c $acorn/host.c -o "$out/host.o"
gcc -O1 -g -shared -fPIC -o "$out/i2cdev.so" i2cdev.c -ldl
cd "$out"
verilator --cc --exe --build -j 2 -O3 --x-initial 0 --x-assign 0 -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD \
  -Wno-MULTIDRIVEN --top-module board -Mdir . -CFLAGS "-O2 -std=c++17" -LDFLAGS -pthread -o sim \
  public.vlt cells.v top.v sram_ecp5.v chameleon.v sim.cpp host.o > log 2>&1 || { tail -30 log; exit 1; }
