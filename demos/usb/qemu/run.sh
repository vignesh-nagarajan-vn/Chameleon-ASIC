#!/usr/bin/env bash
# H1 on the Linux side: a real Linux kernel in QEMU enumerates a USB
# low-speed keyboard that the bridge drives at the packet level, and reads
# the keys it types.
#
#   demos/usb/qemu/run.sh                   # chip via Verilator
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
TYPE="${TYPE:-chameleon typed this}"
TYPE=${TYPE%\\n}
TYPE=${TYPE%$'\n'}
args=()
if [[ ${MODEL:-0} == 1 ]]; then
  args+=(--model)
elif [[ -z ${H1_SIM:-} ]]; then
  mkdir -p "$OUT"
  echo "build: verilating the chip"
  make -C "$USB/sim" fast > "$OUT/build.log" 2>&1 || { tail -n 40 "$OUT/build.log"; exit 1; }
fi
mkdir -p "$OUT" "$WORK"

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

# initramfs: busybox, the three HID modules, and an init that waits for the
# keyboard, reports what the kernel saw, reads one typed line and powers off.
ROOT=$(mktemp -d "$WORK/initramfs.XXXXXXXX")
trap 'rm -rf -- "$ROOT"' EXIT
if [[ ${PAUSE_GUEST:-0} == 1 ]]; then
  args+=(--qmp "$ROOT/qmp.sock")
  set -- -qmp "unix:$ROOT/qmp.sock,server=on,wait=off" "$@"
fi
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
exec 3</dev/tty1
echo "H1: waiting for the keyboard"
for i in $(seq 1 600); do
  for p in /sys/bus/usb/devices/*/product; do
    if grep -q Chameleon "$p" 2>/dev/null && grep -qi 1209 /proc/bus/input/devices; then dev=$(dirname "$p"); break 2; fi
  done
  sleep 0.1
done
if [ -z "${dev:-}" ]; then echo "H1: RESULT no device"; dmesg | tail -30; poweroff -f; fi
echo "H1: device $(cat $dev/idVendor):$(cat $dev/idProduct) speed $(cat $dev/speed) Mb/s"
echo "H1: manufacturer '$(cat $dev/manufacturer)' product '$(cat $dev/product)'"
echo "H1: driver $(basename $(readlink $dev/*:1.0/driver))"
dmesg | grep -E 'usb |input:|hid-generic' | sed 's/^/H1: dmesg /'
echo "H1: ready"
line=$(timeout 60 head -n 1 <&3)
echo "H1: RESULT typed '$line'"
poweroff -f
EOF
chmod +x "$ROOT/init"
(cd "$ROOT" && find . | bin/busybox cpio -o -H newc | gzip -1) > "$WORK/initramfs.gz"

cd "$USB"
: > "$OUT/guest.log"
: > "$OUT/bridge.log"
PYTHONPATH="$USB:${PYTHONPATH:-}:$USB/../../tools" python3 -m usbsim.bridge "${args[@]}" \
  --port "$PORT" --type "$TYPE" --ready-log "$OUT/guest.log" > "$OUT/bridge.log" 2>&1 &
BRIDGE=$!
trap 'kill $BRIDGE 2>/dev/null || true; rm -rf -- "$ROOT"' EXIT
for i in {1..100}; do
  grep -q listening "$OUT/bridge.log" && break
  kill -0 "$BRIDGE" || { cat "$OUT/bridge.log"; exit 1; }
  sleep 0.1
done

ACCEL=tcg
[ -w /dev/kvm ] && ACCEL=kvm
# -cpu max: some Ubuntu builds of BusyBox need AVX, which QEMU's default CPU lacks.
# No terminal on stdin: timeout runs QEMU in a background process group, and
# setting up a terminal from there would stop it.
timeout "${QEMU_TIMEOUT:-300}" "${QEMU:-qemu-system-x86_64}" "$@" -nic none -accel "$ACCEL" -cpu max -m 512 -nographic -no-reboot \
  -kernel "$KERNEL" -initrd "$WORK/initramfs.gz" \
  -append "console=ttyS0 quiet loglevel=4 panic=-1" \
  -device piix3-usb-uhci,id=uhci \
  -chardev "socket,id=redir0,host=127.0.0.1,port=$PORT" \
  -device usb-redir,chardev=redir0,bus=uhci.0 < /dev/null \
  | tee "$OUT/guest.log" | grep --line-buffered '^H1:'
wait "$BRIDGE"
if tr -d '\r' < "$OUT/guest.log" | grep -Fx "H1: RESULT typed '$TYPE'" > /dev/null; then
  echo "run.sh: PASS"
else
  echo "run.sh: FAIL"; exit 1
fi
