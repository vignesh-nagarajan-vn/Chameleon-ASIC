#!/usr/bin/env bash
# Breakpoints on a live bus. A Linux guest reads a temperature sensor and
# writes an EEPROM through the simulated chip. A stock GDB stops both on the
# wire and changes them. sigrok decodes both sides of the chip.
#
#   demos/breakpoints/run.sh
#   SESSION=other.gdb demos/breakpoints/run.sh     # another GDB script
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
TOP=tt_um_vignesh_nagarajan_vn_chameleon
mkdir -p "$B" "$WORK"

if [ ! -x "$B/obj/V$TOP" ] || [ -n "$(find "$HERE/harness.cpp" "$ROOT/src/chameleon.v" -newer "$B/obj/V$TOP")" ]; then
  echo "build: verilating the chip"
  verilator --cc --exe --build -j "$(nproc)" -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module $TOP -Mdir "$B/obj" -CFLAGS "-O2" \
    "$ROOT/src/chameleon.v" "$ROOT/demos/jtag-gdb/rtl/sram_macro.v" "$HERE/harness.cpp" \
    > "$B/verilator.log" 2>&1 || { tail -n 40 "$B/verilator.log"; exit 1; }
fi

if [ -z "${KERNEL:-}" ]; then
  if [ -z "${KVER:-}" ]; then
    KVER=$(LC_ALL=C apt-cache depends linux-image-generic |
           sed -n 's/^ *Depends: linux-image-\([0-9].*-generic\)$/\1/p')
    : "${KVER:?Set KVER or refresh the Ubuntu apt index}"
  fi
  if [ ! -f "$WORK/kernel/boot/vmlinuz-$KVER" ]; then
    (cd "$WORK" && apt-get download "linux-image-$KVER" "linux-modules-$KVER")
    dpkg-deb -x "$WORK"/linux-image-"$KVER"_*.deb "$WORK/kernel"
    dpkg-deb -x "$WORK"/linux-modules-"$KVER"_*.deb "$WORK/kernel"
  fi
  KERNEL="$WORK/kernel/boot/vmlinuz-$KVER"
  MODULES="$WORK/kernel/usr/lib/modules/$KVER"
  [ -d "$MODULES" ] || MODULES="$WORK/kernel/lib/modules/$KVER"
fi

# The guest: busybox and stock kernel modules. The commands it runs are
# the ones anybody would type.
R=$(mktemp -d "$WORK/breakpoints.XXXXXXXX")
BENCH= GUEST=
trap 'kill $BENCH $GUEST 2>/dev/null || true; rm -rf -- "$R"' EXIT
mkdir -p "$R"/root/{bin,proc,sys,dev,mod}
cp "$(command -v busybox)" "$R/root/bin/busybox"
for m in i2c/busses/i2c-virtio i3c/i3c hwmon/lm75 misc/eeprom/at24; do
  src="$MODULES/kernel/drivers/$m.ko"
  if [ -f "$src.zst" ]; then zstd -q -d -f "$src.zst" -o "$R/root/mod/$(basename $m).ko"
  else cp "$src" "$R/root/mod/"; fi
done
cat > "$R/root/init" <<'EOF'
#!/bin/busybox sh
/bin/busybox --install -s /bin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev
for m in i2c-virtio i3c lm75 at24; do insmod /mod/$m.ko; done
fail() { echo "linux: RESULT $1"; dmesg | tail -n 20; poweroff -f; }
a=$(dirname $(grep -l -i virtio /sys/bus/i2c/devices/i2c-*/name | head -n 1)) || fail 'no adapter'
echo lm75 0x48 > $a/new_device
echo 24c02 0x50 > $a/new_device
t=$(ls $a/*-0048/hwmon/hwmon*/temp1_input) || fail 'no sensor'
e=$(ls $a/*-0050/eeprom) || fail 'no EEPROM'
echo   # the BIOS leaves an unfinished line
echo "linux: $(uname -sr), $(cat $a/name)"
echo "linux: temp1_input = $(cat $t)"
echo "linux: ready"
for i in $(seq TRIES); do
  v=$(cat $t)
  [ "$v" != 21000 ] && break
  sleep 0.1
done
echo "linux: temp1_input = $v"
echo "linux: temp1_input = $(cat $t)"
printf 'temp=21' > $e
echo "linux: wrote 'temp=21' to the EEPROM"
echo "linux: the EEPROM says '$(head -c 7 $e)'"
echo "linux: errors in dmesg: $(dmesg | grep -ciE 'i2c.*(error|fail|timeout)|lm75.*(error|fail)')"
echo "linux: RESULT done"
poweroff -f
EOF
sed -i "s/TRIES/${TRIES:-2400}/" "$R/root/init"
chmod +x "$R/root/init"
(cd "$R/root" && find . | bin/busybox cpio -o -H newc 2>/dev/null | gzip -1) > "$R/initramfs.gz"

: > "$B/bench.log"; : > "$B/guest.log"
PYTHONPATH="$HERE" "${PYTHON:-python3}" "$HERE/bench.py" "$B/obj/V$TOP" "$B/lines.txt" "$R/i2c.sock" $PORT \
  > "$B/bench.log" 2>&1 &
BENCH=$!
fail() { echo "run.sh: FAIL, $1"; tail -n 20 "$B/bench.log"; tail -n 20 "$B/guest.log"; exit 1; }
for _ in $(seq 100); do grep -q ready "$B/bench.log" && break; sleep 0.1; done

ACCEL=tcg
[ -w /dev/kvm ] && ACCEL=kvm
timeout "${QEMU_TIMEOUT:-400}" "${QEMU:-qemu-system-x86_64}" "$@" -nic none -accel "$ACCEL" -cpu max \
  -m 512 -nographic -no-reboot -kernel "$KERNEL" -initrd "$R/initramfs.gz" \
  -append "console=ttyS0 quiet loglevel=3 panic=-1" \
  -object memory-backend-memfd,id=mem,size=512M,share=on -numa node,memdev=mem \
  -chardev "socket,id=i2c,path=$R/i2c.sock" -device vhost-user-i2c-pci,chardev=i2c \
  < /dev/null > "$B/guest.log" 2>&1 &
GUEST=$!
for _ in $(seq 2400); do
  grep -q 'linux: ready' "$B/guest.log" && break
  kill -0 $GUEST 2>/dev/null || fail 'the guest ended early'
  sleep 0.1
done
grep -q 'linux: ready' "$B/guest.log" || fail 'the guest is not ready'

echo '$ gdb -x session.gdb'
LD_LIBRARY_PATH= timeout 120 "${GDB:-gdb}" -nx -q -batch -ex "set architecture i386" -ex "target remote 127.0.0.1:$PORT" -x "${SESSION:-$HERE/session.gdb}" 2>&1 | tee "$B/gdb.txt"
wait $GUEST || fail 'the guest'
GUEST=
kill $BENCH
wait $BENCH 2>/dev/null || true
BENCH=
echo; tr -d '\r' < "$B/guest.log" | grep '^linux:' | tee "$B/linux.txt"
echo; grep 'held for' "$B/bench.log"
echo; "${PYTHON:-python3}" "$HERE/judge.py" "$B" || fail 'the judges disagree'
echo 'run.sh: PASS'
