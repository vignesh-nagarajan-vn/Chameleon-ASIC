#!/usr/bin/env bash
# G5 spike (H2): GDB debugs a Hazard3 core in Verilator through its JTAG DTM.
#   Hazard3 tb (Verilator, JTAG remote_bitbang server on :9824)
#   <- OpenOCD (OSS CAD Suite, remote_bitbang adapter, GDB server on :3333)
#   <- gdb-multiarch (Ubuntu deb unpacked without root)
# Here OpenOCD drives Hazard3's JTAG pins directly. In H2 proper, Chameleon's
# JTAG firmware sits between them. Needs the builds described in G5.md.
set -euo pipefail
source ~/asic/env.sh
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HZ="$HOME/g5work/Hazard3"
W="$HOME/g5work/h2"
GDB="$HOME/asic/g5-qemu/root2/usr/bin/gdb-multiarch"
mkdir -p "$W"

"$HZ/test/sim/tb_verilator/tb" --bin "$W/count.bin" --port 9824 --jtagdump "$W/jtag.dump" > "$W/tb.log" 2>&1 &
TB=$!
sleep 1
openocd -f "$HERE/openocd.cfg" > "$W/openocd.log" 2>&1 &
OCD=$!
trap 'kill $OCD $TB 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do grep -q "Listening on port 3333" "$W/openocd.log" && break; sleep 0.5; done
start=$(date +%s.%N)
timeout 300 "$GDB" -batch -x "$HERE/gdb.cmd" "$W/count.elf" 2>&1 | tee "$W/gdb.log"
end=$(date +%s.%N)
awk -v a="$start" -v b="$end" 'BEGIN{printf "GDB session: %.1f s\n", b-a}'
echo "==== openocd ===="; grep -v "^$" "$W/openocd.log" | head -20
kill $OCD $TB 2>/dev/null || true; sleep 1
python3 "$HERE/jtag_count.py" "$W/jtag.dump"
