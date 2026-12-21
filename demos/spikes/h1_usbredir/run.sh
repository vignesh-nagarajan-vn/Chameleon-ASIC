#!/usr/bin/env bash
# G5 spike: boot Linux in QEMU (no sudo, no KVM) with a usb-redir device whose
# far end is fake_device.py. Needs the user-space QEMU and kernel unpacked by
# setup.sh. Usage: bash run.sh [uhci|xhci]
set -euo pipefail
HC="${1:-uhci}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
Q="$HOME/asic/g5-qemu/root"
K="$HOME/asic/g5-qemu/root2"
W="$HOME/g5work"
mkdir -p "$W/mods"
KVER=7.0.0-14-generic
MD="$K/usr/lib/modules/$KVER/kernel/drivers/hid"
for m in "$MD/hid.ko.zst" "$MD/usbhid/usbhid.ko.zst" "$MD/hid-generic.ko.zst"; do
  "$HOME/asic/g5/bin/zstd" -q -d -f "$m" -o "$W/mods/$(basename "$m" .zst)"
done
python3 "$HERE/mkinitramfs.py" "$K/usr/bin/busybox" "$W/mods" "$W/initramfs.cpio.gz"
cp "$K/boot/vmlinuz-$KVER" "$W/vmlinuz"

python3 -u "$HERE/fake_device.py" 4000 > "$W/peer.log" 2>&1 &
PEER=$!
sleep 1
case "$HC" in
  uhci) HCDEV="piix3-usb-uhci,id=hc"; BUS="hc.0" ;;
  xhci) HCDEV="qemu-xhci,id=hc"; BUS="hc.0" ;;
esac
export LD_LIBRARY_PATH="$Q/usr/lib/x86_64-linux-gnu"
export QEMU_MODULE_DIR="$Q/usr/lib/x86_64-linux-gnu/qemu"
start=$(date +%s.%N)
timeout 180 "$Q/usr/bin/qemu-system-x86_64" -L "$Q/usr/share/qemu" -L "$Q/usr/share/seabios" \
  -m 512 -smp 2 -nographic -no-reboot -accel tcg \
  -kernel "$W/vmlinuz" -initrd "$W/initramfs.cpio.gz" \
  -append "console=ttyS0 panic=-1 loglevel=4" \
  -device "$HCDEV" \
  -chardev socket,id=redir0,host=127.0.0.1,port=4000 \
  -device usb-redir,chardev=redir0,id=redir0dev,bus="$BUS" > "$W/guest-$HC.log" 2>&1 || true
end=$(date +%s.%N)
kill $PEER 2>/dev/null || true
awk -v a="$start" -v b="$end" 'BEGIN{printf "QEMU wall time: %.1f s\n", b-a}'
echo "==== guest ($HC) ===="; grep -a "G5\|usb\|hid\|input" "$W/guest-$HC.log" | tail -60
echo "==== peer ===="; cat "$W/peer.log"
