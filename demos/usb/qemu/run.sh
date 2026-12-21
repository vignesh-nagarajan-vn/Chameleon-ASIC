#!/usr/bin/env bash
# H1 on the Linux side: a real Linux kernel in QEMU enumerates a USB
# low-speed keyboard that the bridge drives at the packet level, and reads
# the keys it types.
#
#   demos/usb/qemu/run.sh                   # reference keyboard (usbsim.device)
#   TYPE='echo hi\n' demos/usb/qemu/run.sh  # what the keyboard types
#
# Needs qemu-system-x86_64, busybox (static), zstd and Python 3. No root:
# the kernel and its HID modules come from Ubuntu's packages through
# `apt-get download`, unless KERNEL and MODULES point at them already.
# The guest has a UHCI controller (built into Ubuntu's kernel), which takes
# low-speed devices directly. Results go to demos/usb/qemu/out/.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USB="$(dirname "$HERE")"
OUT="${OUT:-$HERE/out}"
WORK="${WORK:-$HOME/.cache/chameleon/h1}"
PORT="${PORT:-4000}"
TYPE="${TYPE:-chameleon typed this\n}"
KVER="${KVER:-6.8.0-155-generic}"
mkdir -p "$OUT" "$WORK"

if [ -z "${KERNEL:-}" ]; then
  if [ ! -f "$WORK/kernel/boot/vmlinuz-$KVER" ]; then
    (cd "$WORK" && apt-get download "linux-image-$KVER" "linux-modules-$KVER")
    dpkg-deb -x "$WORK"/linux-image-"$KVER"_*.deb "$WORK/kernel"
    dpkg-deb -x "$WORK"/linux-modules-"$KVER"_*.deb "$WORK/kernel"
  fi
  KERNEL="$WORK/kernel/boot/vmlinuz-$KVER"
  MODULES="$WORK/kernel/lib/modules/$KVER"
fi

# initramfs: busybox, the three HID modules, and an init that waits for the
# keyboard, reports what the kernel saw, reads one typed line and powers off.
ROOT="$WORK/initramfs"
rm -rf "$ROOT"
mkdir -p "$ROOT"/{bin,proc,sys,dev,mod}
cp "$(command -v busybox)" "$ROOT/bin/busybox"
for m in hid/hid hid/usbhid/usbhid hid/hid-generic; do
  src="$MODULES/kernel/drivers/$m.ko"
  if [ -f "$src.zst" ]; then zstd -q -d -f "$src.zst" -o "$ROOT/mod/$(basename "$m").ko"
  else cp "$src" "$ROOT/mod/"; fi
done
cat > "$ROOT/init" <<'EOF'
#!/bin/busybox sh
/bin/busybox --install -s /bin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev
for m in hid usbhid hid-generic; do insmod /mod/$m.ko; done
echo "H1: waiting for the keyboard"
for i in $(seq 1 600); do
  for p in /sys/bus/usb/devices/*/product; do
    if grep -q Chameleon "$p" 2>/dev/null; then dev=$(dirname "$p"); break 2; fi
  done
  sleep 0.1
done
if [ -z "${dev:-}" ]; then echo "H1: RESULT no device"; dmesg | tail -30; poweroff -f; fi
echo "H1: device $(cat $dev/idVendor):$(cat $dev/idProduct) speed $(cat $dev/speed) Mb/s"
echo "H1: manufacturer '$(cat $dev/manufacturer)' product '$(cat $dev/product)'"
echo "H1: driver $(basename $(readlink $dev/*:1.0/driver))"
dmesg | grep -E 'usb |input:|hid-generic' | sed 's/^/H1: dmesg /'
line=$(timeout 30 head -n 1 /dev/tty1)
echo "H1: RESULT typed '$line'"
poweroff -f
EOF
chmod +x "$ROOT/init"
(cd "$ROOT" && find . | cpio -o -H newc --quiet | gzip -1) > "$WORK/initramfs.gz"

cd "$USB"
python3 -m usbsim.bridge --port "$PORT" --type "$TYPE" > "$OUT/bridge.log" 2>&1 &
BRIDGE=$!
trap 'kill $BRIDGE 2>/dev/null || true' EXIT
sleep 1

ACCEL=tcg
[ -w /dev/kvm ] && ACCEL=kvm
timeout "${QEMU_TIMEOUT:-300}" qemu-system-x86_64 -accel "$ACCEL" -m 512 -nographic -no-reboot \
  -kernel "$KERNEL" -initrd "$WORK/initramfs.gz" \
  -append "console=ttyS0 quiet loglevel=4 panic=-1" \
  -device piix3-usb-uhci,id=uhci \
  -chardev "socket,id=redir0,host=127.0.0.1,port=$PORT" \
  -device usb-redir,chardev=redir0,bus=uhci.0 \
  | tee "$OUT/guest.log" | grep --line-buffered '^H1:' || true
wait $BRIDGE 2>/dev/null || true
grep -q "H1: RESULT typed" "$OUT/guest.log"
