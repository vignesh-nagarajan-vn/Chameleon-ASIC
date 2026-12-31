#!/bin/bash
# From Byte to Code with everything on one FPGA board, on the Raspberry Pi of a borrowed card:
#   bash fpga/debugger/pi/all.sh                    everything in ../README.md. Started again, it goes on where it stopped
#   bash fpga/debugger/pi/all.sh STEP...            only these steps, for example `check session pcf8523`
#   bash fpga/debugger/pi/all.sh again STEP "WHY"   puts a spoiled step aside, with its cause, and runs it again
#   bash fpga/debugger/pi/all.sh clean              only let go of the wires and stop what is left of a run
# It needs nothing but this clone. The FPGA gets ../pi/debugger.bit.xz, the flash memory of the card stays as it is.
# Everything lands in ../build/run, and at the end in one file, ~/debugger-HOST.tar.xz.
# Without a board: SIM=../build.sh's simulation bash all.sh. Then nothing is loaded and no pin is touched.
{ # bash reads all of this before it begins, so a `git pull` in the middle of a run does no harm
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$here/../../.." && pwd)
SIM=${SIM:-}
if [ -z "$SIM" ] && [ "$(id -u)" != 0 ]; then       # the pins and the PIO belong to root
  exec sudo HOME="$HOME" RUN="${RUN:-}" LIMIT="${LIMIT:-}" bash "$here/all.sh" "$@"
fi
RUN=${RUN:-$here/../build/run}
LIMIT=${LIMIT:-420}                                 # seconds for one session. Longest on a board, as planned: 90
mkdir -p "$RUN/done" "$RUN/log" && RUN=$(cd "$RUN" && pwd) || exit 1
WIRES="3 4 14 15"

case "$(uname -m)-$(getconf LONG_BIT)" in aarch64-64) kind=aarch64 ;; aarch64-32 | armv7l-*) kind=armhf ;; *) kind=none ;; esac
board=${SIM:-$here/board-$kind}

job=
family() { local c; for c in $(pgrep -P "$1"); do family "$c"; done; echo "$1"; }
clean() {
  if [ -n "$job" ]; then                            # Ctrl+C in the middle of a step: GDB, OpenOCD and the rest
    kill -TERM $(family "$job") 2> /dev/null; sleep 1; job=
  fi
  # Only the programs of this run: each has this folder in its command line
  pkill -f "$RUN/.*obj/Vw2c_top" 2> /dev/null && sleep 1
  [ -n "$SIM" ] || {
    timeout 30 "$board" idle 2> /dev/null           # the FPGA lets go of the wires first
    for p in $WIRES; do pinctrl set "$p" ip; done
    # ... and then they are what they were before
    [ ! -s "$RUN/pins.txt" ] || while read -r p f; do pinctrl set "$p" "$f"; done < "$RUN/pins.txt"
  } 2> /dev/null
  [ -z "${SUDO_UID:-}" ] || chown -R "$SUDO_UID:$SUDO_GID" "$RUN" "$here/../build" 2> /dev/null
}
[ "${1:-}" != clean ] || { clean; exit; }
# One run at a time
exec 8> "$RUN/lock"
flock -n 8 || { echo "all.sh is already running" >&2; exit 1; }

now() { date -u +%FT%TZ; }
aside() {                                           # aside STEP WHY: keep what is there, and forget that it was done
  local to n=1
  while to=$RUN/spoiled/$1-$n; [ -e "$to" ]; do n=$((n + 1)); done
  mkdir -p "$to"
  echo "$2" > "$to/why.txt"
  mv "$RUN/w2c/$1" "$RUN/rb/$1-before" "$RUN/rb/$1-after" "$RUN/planted/$1" "$RUN/log/$1.txt" "$to/" 2> /dev/null
  # Under another name: the folder of a scene is called like its mark, and mv does not put one over the other
  [ ! -e "$RUN/done/$1" ] || mv "$RUN/done/$1" "$to/done.txt" || { echo "cannot put $1 aside" >&2; exit 1; }
  printf '%s\t%s\tput aside\t%s\n' "$(now)" "$1" "$2" >> "$RUN/steps.tsv"
}
if [ "${1:-}" = again ]; then
  [ $# = 3 ] || { echo 'all.sh again STEP "WHY"' >&2; exit 2; }
  aside "$2" "$3"
  set -- "$2"
fi

trap 'clean' EXIT
trap 'exit 130' INT TERM HUP

SCENES="session fixed zephyr zephyr-fixed live letgo zephyr-letgo"
BUGS=$(sed -n 's/^name = "\(.*\)"/\1/p' "$root/demos/real-bugs/bugs.toml")
ALL="check $SCENES planted-device planted-list $BUGS"
for s; do case " $(echo $ALL) " in *" $s "*) ;; *) echo "no step $s. There are: $(echo $ALL)" >&2; exit 2 ;; esac; done

# --- what the Pi lacks ---
if [ -z "$SIM" ]; then
  for tool in openFPGALoader gpiodetect pinctrl xz python3; do
    command -v $tool > /dev/null || { echo "STOP: $tool is missing on this Pi. Take another board" >&2; exit 1; }
  done
  for p in gdb-multiarch openocd; do
    command -v $p > /dev/null || (apt-get install -y -qq $p || { apt-get update -qq && apt-get install -y -qq $p; }) \
      > "$RUN/log/apt-$p.txt" 2>&1 < /dev/null || { echo "STOP: cannot install $p, see build/run/log/apt-$p.txt" >&2; exit 1; }
  done
fi
if [ ! -e "$RUN/unpacked" ]; then
  tar -xJf "$here/programs.tar.xz" -C "$RUN" && cp -r "$RUN/programs/." "$RUN/" && rm -r "$RUN/programs" && mkdir -p "$RUN/planted" &&
    cp -r "$RUN/w2c/." "$RUN/planted/" && cp -r "$RUN/rb/pcf8523-"*.elf "$RUN/rb/src" "$RUN/rb/generated" "$RUN/planted/" &&
    touch "$RUN/unpacked" || { echo "STOP: cannot unpack the programs. Is the disk full?" >&2; exit 1; }
fi
for d in w2c rb planted; do mkdir -p "$RUN/$d/obj"; ln -sfn "$board" "$RUN/$d/obj/Vw2c_top"; done
export PYTHONPATH="$RUN/py${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1 JOBS=1 PORT=${PORT:-9800} DEVICE=
python3 "$here/sigrok.py" "$RUN/py" > "$RUN/log/sigrok.txt" 2>&1 || true
judging=yes
python3 -c 'import sigrokdecode' 2> /dev/null || { judging=no; echo "No sigrok here, so the recordings are judged later. The runs go on"; }
{
  echo "started $(now)"; echo "host $(hostname)"; uname -a; grep PRETTY /etc/os-release
  [ ! -e /proc/device-tree/model ] || { tr -d '\0' < /proc/device-tree/model; echo; }
  openocd --version 2>&1 | head -1; "${GDB:-gdb-multiarch}" --version | head -1; python3 --version
  echo "commit $(git -c safe.directory='*' -C "$root" rev-parse HEAD)"
  sha256sum "$here/debugger.bit.xz" "$board" "$here/programs.tar.xz" 2> /dev/null
  echo "simulated: ${SIM:-no}"
} >> "$RUN/setup.txt"

# --- the design ---
design() {                                          # is it in the FPGA? If not, load it
  [ -z "$SIM" ] || return 0
  timeout 30 "$board" idle > /dev/null 2>&1 && return 0
  [ -s "$RUN/pins.txt" ] || for p in $WIRES; do pinctrl get "$p" | sed -n 's/^ *\([0-9]*\): *\([a-z0-9]*\) .*/\1 \2/p'; done > "$RUN/pins.txt"
  for p in $WIRES; do pinctrl set "$p" ip; done
  xz -dc "$here/debugger.bit.xz" > "$RUN/debugger.bit"
  {
    now
    echo "$(sed -n 's/^sha256 //p' "$here/BITSTREAM.txt")  $RUN/debugger.bit" | sha256sum -c --quiet &&
      timeout 180 bash "$root/fpga/acorn/pi/load.sh" "$RUN/debugger.bit"
    timeout 30 "$board" idle
  } >> "$RUN/log/load.txt" 2>&1 < /dev/null
}
design || { echo "STOP: the design does not answer after loading:"; tail -3 "$RUN/log/load.txt"; exit 1; }
[ -n "$SIM" ] || echo "The design is in the FPGA"

# --- the steps ---
# Why a run does not count, if a cause is in the logs: the four causes of ../README.md, and no other
cause() {
  local d
  for d; do
    [ -d "$d" ] || continue
    grep -aqs "no answer from the FPGA\|the FPGA takes no command\|no debugger build" "$d/bench.log" && { echo "the link to the FPGA failed"; return; }
    grep -aqs "JTAG pins are in use" "$d/bench.log" && { echo "another program held the JTAG pins"; return; }
    grep -aqs "^PIO \|^/dev/pio0" "$d/bench.log" && { echo "the recorder did not start"; return; }
    grep -aqs '"complete": false' "$d/witness.json" && { echo "the recorder lost samples"; return; }
  done
  return 1
}
settle() {                                          # bench.py ends before the board has written its recording
  local k
  for k in $(seq 300); do pgrep -f "Vw2c_top $RUN/" > /dev/null || return 0; sleep .2; done
}
work() {
  case "$1" in
    check) timeout -k 5 120 "$board" check ${WORDS:-} ;;
    planted-device)                                 # the sensor says 0 degrees. The judge must notice
      (cd "$root/fpga/debugger" && B=$RUN/planted PLANT=1:0:0 LIMIT=$LIMIT timeout -k 20 $((LIMIT + 60)) python3 scenes.py session) &&
        settle && rm -rf "$RUN/planted/planted-device" && mv "$RUN/planted/session" "$RUN/planted/planted-device" ;;
    planted-list)                                   # right and wrong swapped: GDB must stop after the fix, and not before
      (cd "$root/fpga/debugger" && B=$RUN/planted timeout -k 20 $((2 * LIMIT + 60)) python3 scenes.py --plant pcf8523) ;;
    *)
      case " $SCENES " in
        *" $1 "*) (cd "$root/fpga/debugger" && B=$RUN/w2c LIMIT=$LIMIT timeout -k 20 $((LIMIT + 60)) python3 scenes.py "$1") ;;
        *) (cd "$root/demos/real-bugs" && B=$RUN/rb timeout -k 20 $((2 * LIMIT)) python3 run.py "$1") ;;
      esac ;;
  esac
}
verdict() {                                         # one word: ok, FAIL, or ran if nobody can judge here
  case "$1" in
    check) grep -q '"check": "pass"' "$RUN/log/check.txt" && echo ok || echo FAIL ;;
    *) [ $judging = yes ] || { echo ran; return; }
       timeout 120 python3 "$root/fpga/debugger/results.py" step "$RUN" "$1" 2>> "$RUN/log/judge.txt" || echo FAIL ;;
  esac
}
count=0 good=0
for s in ${@:-$ALL}; do
  if [ ! -e "$RUN/done/$s" ]; then
    [ ! -e "$RUN/log/$s.txt" ] || aside "$s" "the run was cut off"
    for try in 1 2 3; do
      design || true                                # another user or a reset can have taken it away
      began=$(now) t=$SECONDS
      work "$s" > "$RUN/log/$s.txt" 2>&1 < /dev/null 8>&- &
      job=$!                                        # in the background, or bash would hear Ctrl+C only at its end
      wait "$job"
      code=$? job=
      settle
      why=$(cause "$RUN/w2c/$s" "$RUN/rb/$s-before" "$RUN/rb/$s-after" "$RUN/planted/$s") || break
      [ $try -lt 3 ] || break
      aside "$s" "$why"
    done
    printf '%s\t%s\t%s\t%s\n' "$began" "$s" "$((SECONDS - t))" "$code" | tee -a "$RUN/steps.tsv" > "$RUN/done/$s"
  fi
  v=$(verdict "$s")
  count=$((count + 1)); [ "$v" = FAIL ] || good=$((good + 1))
  printf '%s %s %ss%s' "$s" "$v" "$(cut -f3 "$RUN/done/$s")" "$([ $((count % 5)) = 0 ] && echo '\n' || echo ' | ')" | sed 's/\\n$/\n/'
  if [ "$s" = check ] && [ "$v" = FAIL ]; then
    echo; echo "STOP: the self-test failed, so nothing else would count:"; tail -2 "$RUN/log/check.txt"; rm "$RUN/done/check"; exit 1
  fi
done
echo
echo "ended $(now)" >> "$RUN/setup.txt"

# --- one file ---
out=${OUT:-$HOME}/debugger-$(hostname).tar.xz
tar --exclude='*.elf' --exclude=obj --exclude=src --exclude=zephyr-src --exclude=generated --exclude=py --exclude=unpacked --exclude=lock \
  --exclude=debugger.bit --transform "s|^\.|debugger-$(hostname)|" -C "$RUN" -cJf "$out" . && [ -z "${SUDO_UID:-}" ] || chown "$SUDO_UID:$SUDO_GID" "$out"
echo "$good of $count steps without a failure. Steps put aside: $(find "$RUN/spoiled" -name why.txt 2> /dev/null | wc -l)"
echo "Everything is in $out"
exit
}
