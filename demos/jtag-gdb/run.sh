#!/usr/bin/env bash
# H2 demo, one command: GDB > OpenOCD > TCP > host SPI > Chameleon engine 0 >
# JTAG pins > Hazard3. Builds what is missing, runs the GDB session in
# session.gdb and writes the logs to build/.
#
# Needs: verilator, a C++ compiler, python3, openocd (0.12, remote_bitbang),
# gdb-multiarch (or riscv*-gdb) and a RISC-V GCC (riscv64-unknown-elf-gcc).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
B="$HERE/build"
PORT="${H2_PORT:-9824}"
H2_HARNESS_ARGS="${H2_HARNESS_ARGS:-}"

GDB="${GDB:-$(command -v gdb-multiarch || command -v riscv64-unknown-elf-gdb || command -v riscv32-unknown-elf-gdb || true)}"
OPENOCD="${OPENOCD:-openocd}"
[ -n "$GDB" ] || { echo "run.sh: no RISC-V capable gdb found (set GDB=...)"; exit 1; }

"$HERE/build.sh"

pids=()
cleanup() { for p in "${pids[@]}"; do kill "$p" 2>/dev/null || true; done; wait 2>/dev/null || true; }
trap cleanup EXIT

start=$(date +%s.%N)
"$B/obj/Vh2_top" --load "$B/jtag.load" --port "$PORT" $H2_HARNESS_ARGS > "$B/harness.log" 2>&1 &
pids+=($!)
for _ in $(seq 50); do grep -q "server on" "$B/harness.log" 2>/dev/null && break; sleep 0.1; done
cat "$B/harness.log"

sed "s/remote_bitbang port .*/remote_bitbang port $PORT/" "$HERE/openocd.cfg" > "$B/openocd.cfg"
"$OPENOCD" -f "$B/openocd.cfg" > "$B/openocd.log" 2>&1 &
ocd=$!
pids+=($ocd)
for _ in $(seq 600); do
  grep -q "Listening on port 3333 for gdb" "$B/openocd.log" 2>/dev/null && break
  kill -0 "$ocd" 2>/dev/null || { cat "$B/openocd.log"; echo "run.sh: openocd exited"; exit 1; }
  sleep 0.5
done
grep -E "Info|Error|Warn" "$B/openocd.log" | sed 's/^/openocd: /'

echo "run.sh: GDB session (session.gdb)"
(cd "$B" && "$GDB" -q -batch -x "$HERE/session.gdb" "$B/counter.elf") 2>&1 | tee "$B/gdb.log"

kill "$ocd" 2>/dev/null || true
wait "$ocd" 2>/dev/null || true
wait "${pids[0]}" 2>/dev/null || true
end=$(date +%s.%N)
cat "$B/harness.log" | sed -n '/disconnected/,$p'
printf 'run.sh: wall time %.1f s from harness start to the end\n' "$(echo "$end - $start" | bc -l)"

grep -q 'Breakpoint 1, report (value=value@entry=0)' "$B/gdb.log" \
  && grep -q 'Breakpoint 1, report (value=value@entry=1)' "$B/gdb.log" \
  && grep -q 'in main () at counter.c' "$B/gdb.log" \
  && grep -q 'Inferior 1 (Remote target) detached' "$B/gdb.log" \
  || { echo "run.sh: FAIL, the GDB session did not complete"; exit 1; }
echo "run.sh: PASS"
