#!/usr/bin/env bash
# From a byte on a wire to the line of C behind it, with one chip on both.
#
#   bash demos/wire-to-code/run.sh            all scenes, side by side
#   bash demos/wire-to-code/run.sh session    one: session, live, fixed or letgo
#   bash demos/wire-to-code/run.sh zephyr     the same on Zephyr's I2C driver:
#                                             zephyr, zephyr-fixed, zephyr-letgo
#   bash demos/wire-to-code/run.sh export     every byte, for the website: export, export-fixed
#   bash demos/wire-to-code/run.sh play       a GDB prompt of your own
#   PROGRAM=zephyr bash demos/wire-to-code/run.sh play
#
# Needs verilator, a C++ compiler, make, git, python3 with pysigrok, openocd
# (0.12, remote_bitbang), gdb-multiarch and riscv64-unknown-elf-gcc. The first
# run fetches Hazard3 and one driver of Zephyr, both at fixed commits.
# Everything lands in build/.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export B="${B:-$HERE/build}"
PORT="${PORT:-9930}"
PYTHON="${PYTHON:-python3}"
GDB="${GDB:-gdb-multiarch}"
OPENOCD="${OPENOCD:-openocd}"
SCENES="${*:-session live fixed letgo zephyr zephyr-fixed zephyr-letgo export export-fixed}"

for tool in verilator make git "$PYTHON" "$OPENOCD" "$GDB" "${CROSS:-riscv64-unknown-elf-}gcc"; do
  command -v "$tool" > /dev/null || { echo "run.sh: $tool is not installed" >&2; exit 2; }
done
"$PYTHON" -c 'import sigrokdecode' 2>/dev/null ||
  { echo "run.sh: $PYTHON has no pysigrok (test/requirements.txt), which judges the run" >&2; exit 2; }
bash "$HERE/build.sh"

ready() {   # LOG TEXT PID: wait until the program says so
  for _ in $(seq 300); do
    grep -q "$2" "$1" && return
    kill -0 "$3" 2>/dev/null || break
    sleep 0.1
  done
  echo "run.sh: no '$2' in $1" >&2
  tail -n 5 "$1" >&2
  return 1
}

scene() {   # NAME PORT
  local out="$B/$1" program=thermostat source="$HERE/fw" let_go="" arguments=(-batch -x "$HERE/$1.gdb")
  case "$1" in
    fixed) program=fixed ;;
    zephyr-fixed | export-fixed) program=zephyr-fixed ;;
    zephyr* | export) program=zephyr ;;
    play) program=${PROGRAM:-thermostat} arguments=(-ex load -ex 'monitor record writes') ;;
  esac
  case "$1" in
    *letgo) let_go=1 ;;
    export*) arguments=(-batch -x "$HERE/export.gdb") ;;      # for the website, export.py
  esac
  case "$program" in zephyr*) source="$B/zephyr-src:$HERE/zephyr" ;; esac
  PROGRAM="$B/$program.elf" LET_GO=$let_go "$PYTHON" "$HERE/bench.py" "$B/obj/Vw2c_top" "$out/lines.txt" "$2" $(($2 + 1)) $(($2 + 2)) \
    > "$out/bench.log" 2>&1 &
  bench=$! ocd=""
  # OpenOCD first: it aborts if its adapter goes away
  trap 'kill $ocd 2>/dev/null && wait $ocd || true; kill $bench 2>/dev/null; wait' EXIT
  ready "$out/bench.log" 'bench: ready' $bench
  "$OPENOCD" -c "set JTAG_PORT $2" -c "set GDB_PORT $(($2 + 1))" -f "$HERE/openocd.cfg" \
    > "$out/openocd.log" 2>&1 &
  ocd=$!
  ready "$out/openocd.log" 'for gdb connections' $ocd
  local run=("$GDB" -nx -q -ex "directory $source" -ex 'set architecture riscv:rv32'
    -ex 'set tcp connect-timeout 30' -ex "target extended-remote 127.0.0.1:$(($2 + 2))"
    "${arguments[@]}" "$B/$program.elf")
  case "$SCENES" in
    play) "${run[@]}" ;;
    "$1") timeout "${LIMIT:-600}" "${run[@]}" 2>&1 | tee "$out/gdb.txt" ;;     # alone: watch it live
    *) timeout "${LIMIT:-600}" "${run[@]}" > "$out/gdb.txt" 2>&1 ;;
  esac
}

began=$SECONDS port=$PORT jobs=()
for name in $SCENES; do
  mkdir -p "$B/$name"
  for log in gdb.txt bench.log openocd.log lines.txt; do : > "$B/$name/$log"; done
done
if [ "$SCENES" = play ]; then
  scene play "$PORT"
  exit
fi
for name in $SCENES; do         # one for each core: a slow halt moves the controls
  while [ "$(jobs -rp | wc -l)" -ge "${JOBS:-$(nproc)}" ]; do wait -n || true; done
  (scene "$name" $port) & jobs+=($!)
  port=$((port + 3))
done
for job in "${jobs[@]}"; do wait "$job" || true; done
[ ${#jobs[@]} = 1 ] || for name in $SCENES; do
  echo; echo "== $name"
  grep -v '^$' "$B/$name/gdb.txt" || true
done
echo; echo "run.sh: $((SECONDS - began)) s for $SCENES"
"$PYTHON" "$HERE/judge.py" "$B" $SCENES
