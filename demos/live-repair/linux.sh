#!/usr/bin/env bash
# Linux reads a sensor that lies, through the chip. Its own lm75 driver, in a guest of QEMU.
#
#   bash demos/live-repair/linux.sh [READS]        both runs: with the repair, and with nothing
#
# Needs what demos/breakpoints/run.sh needs, without GDB. KERNEL and MODULES can name a kernel.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
READS="${1:-10000}"
DEMO="${DEMO:-$HERE}"           # ../live-swap uses this file with its own bench, scene and judge
B="${OUT:-$DEMO/build/linux}"
WORK="${WORK:-$HOME/.cache/chameleon/h1}"
TOP=tt_um_vignesh_nagarajan_vn_chameleon
mkdir -p "$B" "$WORK"
GDB="${GDB:-true}"
. "$ROOT/demos/breakpoints/setup.sh"

R=$(mktemp -d "$WORK/repair.XXXXXXXX")
trap 'kill $(jobs -p) 2>/dev/null || true; rm -rf -- "$R"' EXIT
mkdir -p "$R"/root/{bin,proc,sys,dev,mod}
cp "$(command -v busybox)" "$R/root/bin/busybox"
for m in i2c/busses/i2c-virtio i3c/i3c hwmon/lm75; do
  src="$MODULES/kernel/drivers/$m.ko"
  if [ -f "$src.zst" ]; then zstd -q -d -f "$src.zst" -o "$R/root/mod/$(basename $m).ko"; else cp "$src" "$R/root/mod/"; fi
done
cat > "$R/root/init" <<'END'
#!/bin/busybox sh
/bin/busybox --install -s /bin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev
for m in i2c-virtio i3c lm75; do insmod /mod/$m.ko; done
fail() { echo "linux: RESULT $1"; dmesg | tail -n 20; poweroff -f; }
a=$(dirname $(grep -l -i virtio /sys/bus/i2c/devices/i2c-*/name | head -n 1)) || fail 'no adapter'
echo
echo "linux: $(uname -sr), $(cat $a/name)"
. /scene
echo "linux: errors in dmesg: $(dmesg | grep -ciE 'i2c.*(error|fail|timeout)|lm75.*(error|fail)')"
echo "linux: RESULT done"
poweroff -f
END
sed "s/READS/$READS/" "$DEMO/guest.sh" > "$R/root/scene"
chmod +x "$R/root/init"
(cd "$R/root" && find . | bin/busybox cpio -o -H newc 2>/dev/null | gzip -1) > "$R/initramfs.gz"

one() {   # repair or nothing, or one of KINDS
  "${PYTHON:-python3}" "$DEMO/linux.py" "$B/obj/V$TOP" "$B/$1.lines" "$R/$1" "$1" "$B/$1.json" > "$B/$1.bench" 2>&1 &
  local bench=$!
  for _ in $(seq 100); do grep -q ready "$B/$1.bench" && break; sleep 0.1; done
  timeout "${QEMU_TIMEOUT:-2400}" "${QEMU:-qemu-system-x86_64}" -nic none -accel "$([ -w /dev/kvm ] && echo kvm || echo tcg)" \
    -cpu max -m 512 -nographic -no-reboot -kernel "$KERNEL" -initrd "$R/initramfs.gz" \
    -append "console=ttyS0 quiet loglevel=3 panic=-1" \
    -object memory-backend-memfd,id=mem,size=512M,share=on -numa node,memdev=mem \
    -chardev "socket,id=i2c,path=$R/$1" -device vhost-user-i2c-pci,chardev=i2c < /dev/null 2>&1 | stdbuf -o0 tr -d "\r" > "$B/$1.guest"
  touch "$R/$1.end"
  wait $bench
}
for kind in ${KINDS:-repair nothing}; do one $kind & done; wait
"${PYTHON:-python3}" "$DEMO/linux_judge.py" "$B" "$READS" ${2:-}
