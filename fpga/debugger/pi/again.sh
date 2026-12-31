#!/bin/bash
# The repaired programs again, on the Raspberry Pi of a borrowed card (../again/README.md):
#   bash fpga/debugger/pi/again.sh       two to four minutes, and half an hour more with the live tests. Started again, it goes on where it stopped
# First the live tests of fpga/acorn/again/run.sh, if they have no result yet, then the 13 new
# recordings. Everything lands in OUT, which is ~/debug-results/again if it is not set.
#   LIVE=no      only the recordings, about two minutes
#   LIVE=yes     the live tests also if this repository holds files of an earlier run
#   LIVE_MINUTES, REPLAY_MINUTES         the time limits, 75 and 20
#   CHAMHOST     another host program, for the simulated board: no live tests and nothing is loaded
set -u
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
OUT=${OUT:-$HOME/debug-results/again}
mkdir -p "$OUT" && OUT=$(cd "$OUT" && pwd) || exit 1
acorn=$PWD/../../acorn
exec 8> "$OUT/lock"
flock -n 8 || { echo "another again.sh writes to $OUT" >&2; exit 1; }
if [ -e ../build/run/lock ]; then        # of all.sh next to this file: never two on one board
  exec 7< ../build/run/lock
  flock -n 7 || { echo "all.sh is still running on this board" >&2; exit 1; }
fi
note() { echo "$(date -u +%FT%TZ) $*" >> "$OUT/steps.txt"; echo "$*"; }

if [ -n "${CHAMHOST:-}" ]; then
  exec python3 play.py "$OUT"
fi

wires() { timeout -k 5 60 bash "$acorn/pi/all.sh" clean >> "$OUT/clean.txt" 2>&1 < /dev/null 8>&- 7<&-; }
# Stops the live tests: first the scripts, so that nothing new begins, then the wires, then the rest.
# A process that is killed while the clock line is low hangs in the kernel of the Pi.
sid=
stop() {
  [ -n "$sid" ] || return
  sudo pkill -TERM -x -s "$sid" bash; sleep 1
  wires
  sudo pkill -KILL -s "$sid"
  sid=
}
# The other steps run in the background, or bash would hear Ctrl+C only at their end.
job=
family() { local c; for c in $(pgrep -P "$1"); do family "$c"; done; echo "$1"; }
step() { "$@" < /dev/null 8>&- 7<&- & job=$!; wait "$job"; local c=$?; job=; return $c; }
halt() {
  [ -n "$job" ] || return
  sudo kill -TERM $(family "$job") 2> /dev/null; sleep 1
  job=
}
trap 'trap "" INT TERM HUP; halt; stop; wires' EXIT
trap 'exit 130' INT TERM HUP
mkdir -p "$acorn/build"
gcc -O2 -o "$acorn/build/chamhost" "$acorn/host.c" 2>> "$OUT/load.txt" || note "host.c does not compile, see load.txt"

# 1. The live tests. A run that counted is never repeated.
published=$(find "$acorn/again" -type f \( -name RESULTS.md -o -path '*/results/*' \) | sort | head -1)
! grep -qsx done ../again/live/times.txt || published=fpga/debugger/again/live
if [ "${LIVE:-}" = no ]; then
  note "Live tests: left out"
elif grep -qsx done ~/again/times.txt; then
  note "Live tests: done already"
elif [ -n "$published" ] && [ "${LIVE:-}" != yes ]; then
  note "Live tests: the repository has a result (${published#*/../../}), so they do not run"
else
  note "Live tests: about half an hour"
  setsid bash "$acorn/again/run.sh" > "$OUT/live.txt" 2>&1 < /dev/null 8>&- 7<&- &
  sid=$!
  end=$((SECONDS + ${LIVE_MINUTES:-75} * 60))
  while kill -0 "$sid" 2> /dev/null && [ $SECONDS -lt $end ]; do sleep 1; done
  if kill -0 "$sid" 2> /dev/null; then stop; else sid=; fi
  if grep -qsx done ~/again/times.txt; then note "Live tests: at their end"
  else note "Live tests: broke off. Start this again and they go on"; fi
fi
[ ! -d ~/again ] || { mkdir -p "$OUT/live" && cp -r ~/again/. "$OUT/live/"; }

# 2. The bitstream of the first runs, loaded afresh.
export BITSTREAM=$(sed -n 's/^SHA=//p' "$acorn/pi/all.sh")
load() {
  xz -dc "$acorn/chameleon.bit.xz" > "$acorn/build/chameleon.bit" &&
    echo "$BITSTREAM  $acorn/build/chameleon.bit" | sha256sum -c --quiet &&
    timeout -k 5 180 bash "$acorn/pi/load.sh" "$acorn/build/chameleon.bit" &&
    id=$(echo id | timeout 10 "$acorn/build/chamhost") && echo "$id" && [ "${id%% *}" = 43484131 ]
}
loaded=
for try in 1 2; do
  wires
  if step load >> "$OUT/load.txt" 2>&1; then loaded=yes; break; fi
  note "Loading the chip: try $try failed, see load.txt"
done

# 3. The recordings.
code=1
if [ -n "$loaded" ]; then
  note "Recordings: 20 planted errors, 13 recordings, 20 planted errors"
  step timeout --foreground -k 10 "${REPLAY_MINUTES:-20}m" python3 play.py "$OUT" > "$OUT/replay.txt" 2>> "$OUT/replay.err"
  code=$?
  tail -12 "$OUT/replay.txt"
  [ "$code" != 124 ] || note "Recordings: the time was over. Start this again"
fi
echo ---
python3 play.py summary "$OUT" | tee "$OUT/summary.txt"
echo "All of it is in $OUT"
exit "$code"
