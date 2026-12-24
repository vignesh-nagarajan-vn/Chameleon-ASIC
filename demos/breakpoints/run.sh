#!/usr/bin/env bash
# Breakpoints on a live bus. A Linux guest reads a temperature sensor and
# writes an EEPROM through the simulated chip. A stock GDB stops both on the
# wire and changes them. sigrok decodes both sides of the chip.
#
#   demos/breakpoints/run.sh
#   SESSION=other.gdb demos/breakpoints/run.sh     # another GDB script
#   SCENE=reverse demos/breakpoints/run.sh         # a value is wrong: GDB runs
#                                                    the bus backwards to the
#                                                    write that did it
#   SCENE=monitor demos/breakpoints/run.sh         # nothing on the bus is ours:
#                                                    GDB renames a monitor
#   SCENE=patience demos/breakpoints/run.sh        # a stop longer than Linux waits
#   ADAPTER=parport demos/breakpoints/run.sh       # Linux drives SCL and SDA
#                                                    itself (needs QEMU 10.1)
#
# TRIES: how often the guest looks for a changed temperature (default 2400,
# four minutes)
#
# Needs qemu-system-x86_64, gdb, busybox (static), zstd, cpio, verilator, a C++
# compiler, and Python 3 with pysigrok. No root: the kernel comes from Ubuntu's
# packages through `apt-get download`, unless KERNEL and MODULES point at one.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
B="${OUT:-$HERE/build}"
WORK="${WORK:-$HOME/.cache/chameleon/h1}"
PORT="${PORT:-4801}"
SCENE="${SCENE:-sensor}"
case "$SCENE" in
  sensor | reverse) ;;
  monitor | patience) ADAPTER=parport ;;
  *) echo "SCENE is sensor, reverse, monitor or patience" >&2; exit 2 ;;
esac
ADAPTER="${ADAPTER:-virtio}"
SESSION="${SESSION:-$HERE/$([ "$SCENE" = sensor ] && echo session || echo "$SCENE").gdb}"
TOP=tt_um_vignesh_nagarajan_vn_chameleon
mkdir -p "$B" "$WORK"

. "$HERE/setup.sh"

# The guest: busybox and stock kernel modules. The commands it runs are
# the ones anybody would type.
R=$(mktemp -d "$WORK/breakpoints.XXXXXXXX")
BENCH= GUEST= MONITOR_PID=
trap 'kill $BENCH $GUEST $MONITOR_PID 2>/dev/null || true; rm -rf -- "$R"' EXIT
mkdir -p "$R"/root/{bin,proc,sys,dev,mod}
cp "$(command -v busybox)" "$R/root/bin/busybox"
case "$ADAPTER" in
  virtio) DRIVERS="i2c/busses/i2c-virtio" ;;
  parport) DRIVERS="parport/parport parport/parport_pc i2c/algos/i2c-algo-bit i2c/i2c-smbus i2c/busses/i2c-parport" ;;
  *) echo "ADAPTER is virtio or parport" >&2; exit 2 ;;
esac
first="$MODULES/kernel/drivers/${DRIVERS%% *}.ko"
[ -f "$first.zst" ] || [ -f "$first" ] || { echo "run.sh: this kernel's package has no \
${DRIVERS%% *}. The demo needs Ubuntu 26.04. play.sh runs without Linux." >&2; exit 2; }
for m in $DRIVERS i3c/i3c hwmon/lm75 misc/eeprom/at24; do
  src="$MODULES/kernel/drivers/$m.ko"
  if [ -f "$src.zst" ]; then zstd -q -d -f "$src.zst" -o "$R/root/mod/$(basename $m).ko"
  else cp "$src" "$R/root/mod/"; fi
done
cat > "$R/root/init" <<'EOF'
#!/bin/busybox sh
/bin/busybox --install -s /bin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev
for m in DRIVERS; do
  case $m in i2c-parport) insmod /mod/$m.ko type=3 ;; *) insmod /mod/$m.ko ;; esac
done
fail() { echo "linux: RESULT $1"; dmesg | tail -n 20; poweroff -f; }
a=$(dirname $(grep -l -i -e virtio -e parallel /sys/bus/i2c/devices/i2c-*/name | head -n 1)) || fail 'no adapter'
echo   # the BIOS leaves an unfinished line
echo "linux: $(uname -sr), $(cat $a/name)"
. /scene
echo "linux: errors in dmesg: $(dmesg | grep -ciE 'i2c.*(error|fail|timeout)|lm75.*(error|fail)')"
echo "linux: RESULT done"
poweroff -f
EOF
cp "$HERE/guest-$SCENE.sh" "$R/root/scene"
for m in $DRIVERS i3c lm75 at24; do NAMES="${NAMES:-} ${m##*/}"; done
sed -i "s/TRIES/${TRIES:-2400}/; s/DRIVERS/$NAMES/" "$R/root/init" "$R/root/scene"
chmod +x "$R/root/init"
(cd "$R/root" && find . | bin/busybox cpio -o -H newc 2>/dev/null | gzip -1) > "$R/initramfs.gz"

if [ "$SCENE" = monitor ]; then
  # Another QEMU, whose processor never starts. Only its graphics card is used.
  "${QEMU:-qemu-system-x86_64}" "$@" -machine pc -accel tcg -S -display none -vga none -nic none \
    -serial none -monitor none -device ati-vga,model=rv100,addr=5 \
    -qtest "unix:$R/monitor.sock,server=on,wait=off" -qtest-log none < /dev/null > "$B/monitor.log" 2>&1 &
  MONITOR_PID=$!
  for _ in $(seq 100); do [ -S "$R/monitor.sock" ] && break; sleep 0.1; done
  export MONITOR="$R/monitor.sock"
fi
: > "$B/bench.log"; : > "$B/guest.log"
PYTHONPATH="$HERE" "${PYTHON:-python3}" "$HERE/bench.py" "$B/obj/V$TOP" "$B/lines.txt" "$R/i2c.sock" $PORT "$ADAPTER" \
  > "$B/bench.log" 2>&1 &
BENCH=$!
fail() { echo "run.sh: FAIL, $1"; tail -n 20 "$B/bench.log"; tail -n 20 "$B/guest.log"; exit 1; }
for _ in $(seq 100); do grep -q ready "$B/bench.log" && break; sleep 0.1; done

if [ "$ADAPTER" = parport ]; then
  CARD=(-parallel none -device "{\"driver\":\"vfio-user-pci\",\"socket\":{\"type\":\"unix\",\"path\":\"$R/i2c.sock\"}}")
else
  CARD=(-chardev "socket,id=i2c,path=$R/i2c.sock" -device vhost-user-i2c-pci,chardev=i2c)
fi
ACCEL=tcg
[ -w /dev/kvm ] && ACCEL=kvm
timeout "${QEMU_TIMEOUT:-400}" "${QEMU:-qemu-system-x86_64}" "$@" -nic none -accel "$ACCEL" -cpu max \
  -m 512 -nographic -no-reboot -kernel "$KERNEL" -initrd "$R/initramfs.gz" \
  -append "console=ttyS0 quiet loglevel=3 panic=-1" \
  -object memory-backend-memfd,id=mem,size=512M,share=on -numa node,memdev=mem \
  "${CARD[@]}" \
  < /dev/null > "$B/guest.log" 2>&1 &
GUEST=$!
for _ in $(seq 2400); do
  grep -q 'linux: ready' "$B/guest.log" && break
  kill -0 $GUEST 2>/dev/null || fail 'the guest ended early'
  sleep 0.1
done
grep -q 'linux: ready' "$B/guest.log" || fail 'the guest is not ready'

echo "\$ gdb -x $(basename "$SESSION")"
LD_LIBRARY_PATH= timeout 120 "${GDB:-gdb}" -nx -q -batch -ex "set architecture i386" -ex "target remote 127.0.0.1:$PORT" -x "$SESSION" 2>&1 | tee "$B/gdb.txt"
wait $GUEST || {
  [ "$ADAPTER" != parport ] || echo 'Linux waits one second for a held clock with this adapter. If the stop took' \
    'longer, as on a busy machine, it gave up and never got the new value. Run it again.'
  fail 'the guest'
}
GUEST=
kill $BENCH
wait $BENCH 2>/dev/null || true
BENCH=
echo; tr -d '\r' < "$B/guest.log" | grep '^linux:' | tee "$B/linux.txt"
echo; grep 'held for' "$B/bench.log"
echo; "${PYTHON:-python3}" "$HERE/judge.py" "$B" "$SCENE" || fail 'the judges disagree'
echo 'run.sh: PASS'
