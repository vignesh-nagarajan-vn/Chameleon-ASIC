#!/bin/bash
# The SystemVerilog testbench: builds it with Verilator, runs random traffic, then
# breaks one thing at a time to see that the right rule notices.
#   bash testbench/run.sh [RUNS]      each run is 10 rounds with another seed
set -euo pipefail
# shellcheck disable=SC1091
source "$(dirname "${BASH_SOURCE[0]}")/../scripts/env.sh"
RUNS=${1:-10}
JOBS=${JOBS:-$(( $(nproc) < 6 ? $(nproc) : 6 ))}
BUILD=${BUILD:-testbench/build}
mkdir -p "$BUILD"
verilator --binary --timing --assert -O3 -j "$JOBS" --top-module chameleon_tb -Itestbench \
  -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN -Mdir "$BUILD" -o tb -CFLAGS -O2 \
  testbench/chameleon_tb.sv testbench/{uart,spi,i2c}_rules.sv \
  src/chameleon.v demos/jtag-gdb/rtl/sram_macro.v > "$BUILD/build.log" 2>&1 || {
    tail -40 "$BUILD/build.log"
    echo "Built with $(verilator --version). 5.055 works, 5.020 (Ubuntu 24.04) is too old. See testbench/README.md"; exit 1; }

echo "Random traffic: $RUNS runs of 10 rounds"
rm -f "$BUILD"/run-*.log "$BUILD"/fault-*.log
seq "$RUNS" | xargs -P "$JOBS" -I{} sh -c "'$BUILD/tb' +rounds=10 +verilator+seed+{} > '$BUILD/run-{}.log' 2>&1 || true"
awk '/^PASS|^FAIL/ { runs++; bad += /^FAIL/; rounds += $2; words += $4; wrong += $9; broken += $11; busy += $14 }
     / seen / { n = $2; $1 = $2 = $3 = ""; seen[$0] += n }
     END { for (s in seen) printf "  %7d x%s\n", seen[s], s
           printf "%s: %d runs, %d rounds, %d bytes and words compared, %d wrong, %d broken rules, %d clocks with all four in a transfer\n",
                  bad || runs != want ? "FAIL" : "PASS", runs, rounds, words, wrong, broken, busy
           exit bad || runs != want }' want="$RUNS" "$BUILD"/run-*.log || { grep -h -B5 ^FAIL "$BUILD"/run-*.log | head -30; exit 1; }

# fault: the rule or the comparison that has to notice it
FAULTS="push_pull:open_drain sda_glitch:sda_stable scl_early:clock_low scl_short:clock_high sda_late:data_setup
early_start:start_setup short_hold:start_hold early_stop:stop_setup no_pause:bus_free
mosi_glitch:mosi_stable clock_idles_high:clock_rests_low extra_clock:no_clock_unselected select_drops:whole_bytes
clock_spike:no_runt_clock uart_spike:edge_in_place baud_off:edge_in_place stop_bit_low:stop_bit wrong_instruction:-"
echo "Planted faults"
for f in $FAULTS; do echo "$f"; done | xargs -P "$JOBS" -I{} sh -c \
  "f={}; timeout 60 '$BUILD/tb' +rounds=4 +verilator+seed+7 +fault=\${f%%:*} > '$BUILD/fault-'\${f%%:*}.log 2>&1 || true"
missed=0; count=0
for f in $FAULTS; do
  log="$BUILD/fault-${f%%:*}.log" rule=${f##*:}; count=$((count + 1))
  if [ "$rule" = - ]; then ok=$(grep -c '^FAIL' "$log" || true); else ok=$(grep -c "rule broken: $rule\$" "$log" || true); fi
  if [ "$ok" = 0 ]; then echo "  MISSED ${f%%:*} (rule $rule)"; missed=$((missed + 1)); else printf '  %-18s noticed by %s\n' "${f%%:*}" "${rule/#-/the comparison}"; fi
done
[ "$missed" = 0 ] || { echo "FAIL: $missed of $count faults missed"; exit 1; }
echo "PASS: $count of $count planted faults noticed"
