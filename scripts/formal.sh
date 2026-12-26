#!/usr/bin/env bash
# Formal checks (PLAN section 6, level L3): generate the Verilog under proof,
# then run every SymbiYosys task in formal/*/*.sby. Fails if any task fails.
set -eu
source "$(dirname "$0")/env.sh"

mkdir -p formal/build
for target in engine_fifo engine_block lane crossbar host_spi; do
  (cd hw && dune exec --no-print-directory ./bin/generate.exe "$target") \
    > "formal/build/$target.v"
done
python3 scripts/formal_shell.py formal/build
python3 formal/isa/open_block.py formal/build/engine_block.v formal/build/engine_open.v

fail=0
for sby in formal/*/*.sby; do
  dir=$(dirname "$sby")
  name=$(basename "$sby" .sby)
  echo "-- $sby"
  if ! (cd "$dir" && sby -f "$name.sby" > "../build/$name.log" 2>&1); then
    fail=1
    grep -E "DONE|FAIL|Assert|summary" "formal/build/$name.log" | tail -20
  else
    grep -E "DONE" "formal/build/$name.log" | tail -4
  fi
done
exit $fail
