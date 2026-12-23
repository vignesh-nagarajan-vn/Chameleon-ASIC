#!/usr/bin/env bash
# Breakpoints on a serial line. Two Linux guests, a laptop and a server, share
# a serial line that goes through the simulated chip. The laptop types
# `rm -rf /data`. First nobody looks, and the server loses its files. Then a
# stock GDB stops the line on that command and makes it `ls -rl /data`.
#
#   demos/serial-break/run.sh
#
# Needs what demos/breakpoints/run.sh needs. The files that get lost are in
# the server guest's memory; nothing outside the two guests is touched.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
B="${OUT:-$HERE/build}"
WORK="${WORK:-$HOME/.cache/chameleon/h1}"
PORT="${PORT:-4811}"
TOP=tt_um_vignesh_nagarajan_vn_chameleon
mkdir -p "$B" "$WORK"
. "$ROOT/demos/breakpoints/setup.sh"

R=$(mktemp -d "$WORK/serial.XXXXXXXX")
BENCH= A= S=
stop() { kill $BENCH $A $S 2>/dev/null || true; }
trap 'stop; rm -rf -- "${R:?}"' EXIT

# image NAME: a guest of busybox and the init script on stdin
image() {
  mkdir -p "$R/$1"/{bin,proc,sys,dev}
  cp "$(command -v busybox)" "$R/$1/bin/busybox"
  { echo '#!/bin/busybox sh'
    echo '/bin/busybox --install -s /bin'
    echo 'mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev'
    echo 'echo'
    cat; } > "$R/$1/init"
  chmod +x "$R/$1/init"
  (cd "$R/$1" && find . | bin/busybox cpio -o -H newc 2>/dev/null | gzip -1) > "$R/$1.gz"
}
image server <<'EOF'
mkdir /data
echo 1 > /data/orders; echo 2 > /data/payroll; echo 3 > /data/users
stty -F /dev/ttyS1 115200 crtscts
echo "server: $(uname -sr), a shell on ttyS1, /data holds: $(echo $(ls /data))"
echo "server: ready"
sh < /dev/ttyS1 2>&1 | cat > /dev/ttyS1     # Linux echoes what is typed
echo "server: the shell ended, /data holds: $(echo $(ls /data 2>&1))"
poweroff -f
EOF
image laptop <<'EOF'
stty -F /dev/ttyS1 115200 raw -echo crtscts
cat /dev/ttyS1 > /screen &
send() {
  printf '%s\n' "$1" > /dev/ttyS1
  echo "laptop: typed $1"
  n=-1
  while [ $n != $(wc -c < /screen) ]; do n=$(wc -c < /screen); sleep 2; done
}
send 'readlink -f /data'
send 'rm -rf /data'
send 'exit'
tr -d '\r' < /screen | sed 's/^/laptop: screen: /'
echo
poweroff -f
EOF

ACCEL=tcg
[ -w /dev/kvm ] && ACCEL=kvm
EXTRA=("$@")
guest() {       # NAME SOCKET
  timeout "${QEMU_TIMEOUT:-400}" "${QEMU:-qemu-system-x86_64}" "${EXTRA[@]}" -nic none \
    -accel "$ACCEL" -cpu max -m 256 -display none -monitor none -no-reboot \
    -kernel "$KERNEL" -initrd "$R/$1.gz" -append "console=ttyS0 quiet loglevel=3 panic=-1" \
    -serial stdio -chardev "socket,id=wire,path=$2" -serial chardev:wire \
    < /dev/null > "$O/$1.log" 2>&1
}
fail() { echo "run.sh: FAIL, $1"; tail -n 20 "$O"/*.log; exit 1; }
until_line() {  # TEXT FILE
  for _ in $(seq 2400); do grep -q "$1" "$2" && return; sleep 0.1; done
  fail "no '$1' in $2"
}

# round NAME: boots both guests with the chip between them
round() {
  local G= name="$1"
  O="$B/$name"
  mkdir -p "$O"
  for f in bench.log server.log laptop.log gdb.txt linux.txt; do : > "$O/$f"; done
  PYTHONPATH="$HERE" "${PYTHON:-python3}" "$HERE/bench.py" "$B/obj/V$TOP" "$O/lines.txt" \
    "$R/$name-a.sock" "$R/$name-b.sock" "$PORT" > "$O/bench.log" 2>&1 &
  BENCH=$!
  until_line ready "$O/bench.log"
  guest server "$R/$name-b.sock" & S=$!
  until_line 'server: ready' "$O/server.log"
  if [ "$name" = gdb ]; then
    echo '$ gdb -x session.gdb'
    LD_LIBRARY_PATH= timeout 300 "${GDB:-gdb}" -nx -q -batch -ex "set architecture i386" \
      -ex "target remote 127.0.0.1:$PORT" -x "${SESSION:-$HERE/session.gdb}" \
      > "$O/gdb.txt" 2>&1 &
    G=$!
    until_line 'GDB connected' "$O/bench.log"
  fi
  guest laptop "$R/$name-a.sock" & A=$!
  if [ "$name" = gdb ]; then wait $G || fail GDB; cat "$O/gdb.txt"; echo; fi
  wait $A || fail 'the laptop'
  wait $S || fail 'the server'
  kill $BENCH; wait $BENCH 2>/dev/null || true
  BENCH= A= S=
  cat "$O/laptop.log" "$O/server.log" | tr -d '\r' | grep -E '^(laptop|server):' | tee "$O/linux.txt"
}

echo '== Nobody looks: the chip is a piece of wire'
round alone
echo
echo '== GDB is on the line'
round gdb
grep 'held for' "$O/bench.log" || true
echo
"${PYTHON:-python3}" "$HERE/judge.py" "$B" || fail 'the judges disagree'
echo 'run.sh: PASS'
