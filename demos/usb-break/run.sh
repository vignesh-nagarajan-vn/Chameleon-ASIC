#!/usr/bin/env bash
# A breakpoint on the Enter key. A USB keyboard types `rm -rf /data` at a Linux
# shell, and the simulated chip is in its cable. First nobody looks, and the
# files are gone. Then a stock GDB stops the Enter key before Linux gets it and
# makes it Ctrl+C.
#
#   demos/usb-break/run.sh
#
# Needs what demos/breakpoints/run.sh needs. The files that get lost are in
# the guest's memory; nothing outside the guest is touched.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
B="${OUT:-$HERE/build}"
WORK="${WORK:-$HOME/.cache/chameleon/h1}"
PORT="${PORT:-4821}"
TYPED='rm -rf /data'
TOP=tt_um_vignesh_nagarajan_vn_chameleon
HARNESS="$HERE/harness.cpp"
mkdir -p "$B" "$WORK"
. "$ROOT/demos/breakpoints/setup.sh"

R=$(mktemp -d "$WORK/usb.XXXXXXXX")
BENCH= GUEST= KEYS=
stop() { kill $BENCH $GUEST $KEYS 2>/dev/null || true; }
trap 'stop; rm -rf -- "${R:?}"' EXIT

mkdir -p "$R/root"/{bin,proc,sys,dev,mod}
cp "$(command -v busybox)" "$R/root/bin/busybox"
for m in hid/hid hid/usbhid/usbhid hid/hid-generic; do
  src="$MODULES/kernel/drivers/$m.ko"
  if [ -f "$src.zst" ]; then zstd -q -d -f "$src.zst" -o "$R/root/mod/$(basename "$m").ko"
  else cp "$src" "$R/root/mod/"; fi
done
cat > "$R/root/init" <<'EOF'
#!/bin/busybox sh
/bin/busybox --install -s /bin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev
echo
for m in hid usbhid hid-generic; do insmod /mod/$m.ko; done
mkdir /data
echo 1 > /data/orders; echo 2 > /data/payroll; echo 3 > /data/users
export PS1='# '
setsid sh -c 'exec sh < /dev/tty1 > /dev/tty1 2>&1' &   # a shell on the screen
for i in $(seq 600); do
  dev=$(dirname "$(grep -l 'USB Keyboard' /sys/bus/usb/devices/*/product 2>/dev/null | head -n 1)")
  [ "$dev" != . ] && grep -q 'USB Keyboard' /proc/bus/input/devices && break
  sleep 0.1
done
echo "linux: $(uname -sr), usb $(cat $dev/idVendor):$(cat $dev/idProduct) '$(cat $dev/manufacturer) $(cat $dev/product)' at $(cat $dev/speed) Mb/s, driver $(basename $(readlink $dev/*:1.0/driver))"
echo "linux: the shell waits, /data holds: $(echo $(ls /data))"
screen() { fold -w $(stty -F /dev/tty1 size | cut -d ' ' -f 2) /dev/vcs1 | sed 's/ *$//' | grep .; }
for i in $(seq 300); do                               # until a prompt follows the command
  screen > /screen
  sed -n '/# rm -rf .data/,$p' /screen | sed 1d | grep -q '^#' && break
  sleep 0.1
done
grep -A 3 '# rm' /screen | sed 's/^/linux: screen: /'
echo "linux: /data holds: $(echo $(ls /data 2>&1))"
poweroff -f
EOF
chmod +x "$R/root/init"
(cd "$R/root" && find . | bin/busybox cpio -o -H newc 2>/dev/null | gzip -1) > "$R/root.gz"

{ head -c 65520 /dev/zero; printf '\372\364\353\375'; head -c 12 /dev/zero; } > "$R/halt"   # cli; hlt

ACCEL=tcg
[ -w /dev/kvm ] && ACCEL=kvm
fail() { echo "run.sh: FAIL, $1"; tail -n 20 "$O"/*.log; exit 1; }
until_line() {  # TEXT FILE
  for _ in $(seq 2400); do grep -q "$1" "$2" && return; sleep 0.1; done
  fail "no '$1' in $2"
}

# round NAME: boots the guest with the chip in the keyboard's cable
round() {
  local G= name="$1"
  shift
  O="$B/$name"
  mkdir -p "$O"
  for f in bench.log guest.log gdb.txt linux.txt; do : > "$O/$f"; done
  # The keyboard is QEMU's own, in another QEMU. Its BIOS halts the processor.
  rm -f -- "$R/keyboard".*
  "${QEMU:-qemu-system-x86_64}" "$@" -machine pc,i8042=off -accel tcg -m 16 -nodefaults -bios "$R/halt" \
    -display none -device piix3-usb-uhci,id=uhci,addr=4 -device usb-kbd,bus=uhci.0 \
    -qtest "unix:$R/keyboard.qtest,server=on,wait=off" -qtest-log none \
    -qmp "unix:$R/keyboard.qmp,server=on,wait=off" < /dev/null > "$O/keyboard.log" 2>&1 &
  KEYS=$!
  for _ in $(seq 100); do [ -S "$R/keyboard.qmp" ] && break; sleep 0.1; done
  KEYBOARD="$R/keyboard" PYTHONPATH="$HERE" "${PYTHON:-python3}" "$HERE/bench.py" "$B/obj/V$TOP" "$O/lines.txt" \
    "$PORT" "$((PORT + 1))" "$O/guest.log" "$TYPED" > "$O/bench.log" 2>&1 &
  BENCH=$!
  until_line ready "$O/bench.log"
  if [ "$name" = gdb ]; then
    echo '$ gdb -x session.gdb'
    LD_LIBRARY_PATH= timeout 300 "${GDB:-gdb}" -nx -q -batch -ex "set architecture i386" \
      -ex "target remote 127.0.0.1:$((PORT + 1))" -x "${SESSION:-$HERE/session.gdb}" \
      > "$O/gdb.txt" 2>&1 &
    G=$!
    until_line 'GDB connected' "$O/bench.log"
  fi
  timeout "${QEMU_TIMEOUT:-300}" "${QEMU:-qemu-system-x86_64}" "$@" -nic none -accel "$ACCEL" \
    -cpu max -m 512 -display none -monitor none -no-reboot -serial stdio \
    -kernel "$KERNEL" -initrd "$R/root.gz" -append "console=ttyS0 quiet loglevel=3 panic=-1" \
    -device piix3-usb-uhci,id=uhci -chardev "socket,id=cable,host=127.0.0.1,port=$PORT" \
    -device usb-redir,chardev=cable,bus=uhci.0 < /dev/null > "$O/guest.log" 2>&1 &
  GUEST=$!
  if [ "$name" = gdb ]; then wait $G || fail GDB; cat "$O/gdb.txt"; echo; fi
  wait $GUEST || fail "the guest: $(tail -n 5 "$O/guest.log")"
  wait $BENCH || fail 'the bench'
  kill $KEYS 2>/dev/null || true
  BENCH= GUEST= KEYS=
  tr -d '\r' < "$O/guest.log" | grep '^linux:' | tee "$O/linux.txt"
}

echo '== Nobody looks: the chip is a piece of cable'
round alone "$@"
echo
echo '== GDB is on the cable'
round gdb "$@"
grep -E 'held for|quiet' "$O/bench.log" || true
echo
[ -f "$HERE/judge.py" ] || exit 0
"${PYTHON:-python3}" "$HERE/judge.py" "$B" || fail 'the judges disagree'
echo 'run.sh: PASS'
