"""Build a tiny initramfs (newc cpio, gzip) without root: busybox, HID modules, init.

Usage: python3 mkinitramfs.py BUSYBOX MODDIR OUT.cpio.gz
MODDIR holds hid.ko, usbhid.ko, hid-generic.ko (already decompressed).
"""

import gzip
import os
import sys

INIT = r'''#!/bin/busybox sh
/bin/busybox --install -s /bin
mkdir -p /proc /sys /dev /tmp
mount -t proc proc /proc
mount -t sysfs sys /sys
mount -t devtmpfs dev /dev
for m in hid usbhid hid-generic; do insmod /lib/$m.ko; done
echo "G5: waiting for the redirected device"
sleep 6
echo "G5: ---- dmesg (usb, hid, input) ----"
dmesg | grep -i -E "usb|hid|input" | grep -v -i "registered new"
echo "G5: ---- sysfs ----"
for d in /sys/bus/usb/devices/[0-9]-[0-9]*; do
  [ -f $d/idVendor ] && echo "$(basename $d) $(cat $d/idVendor):$(cat $d/idProduct) speed=$(cat $d/speed) $(cat $d/product)"
done
echo "G5: ---- key events on the keyboard (6 s) ----"
for e in /sys/class/input/event*; do
  n=$(basename $e); echo "$n: $(cat $e/device/name)"
done
EV=$(grep -l -i chameleon /sys/class/input/event*/device/name | head -1 | cut -d/ -f5)
if [ -n "$EV" ]; then
  timeout 6 cat /dev/input/$EV > /tmp/ev
  echo "G5: $(wc -c < /tmp/ev) bytes of input events"
  # struct input_event on x86_64: 16 bytes time, u16 type, u16 code, s32 value
  hexdump -v -e '4/4 "%x " 2/2 " %u" 1/4 " %d" "\n"' /tmp/ev | awk '$5 == 1 {print "G5 key code", $6, ($7 ? "down" : "up")}' | head -12
fi
echo "G5: done"
poweroff -f
'''


class Cpio:
    def __init__(self):
        self.out = bytearray()
        self.ino = 1

    def add(self, name, mode, data=b''):
        hdr = '070701' + ''.join(f'{v:08x}' for v in (
            self.ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name) + 1, 0))
        self.ino += 1
        self.out += hdr.encode() + name.encode() + b'\0'
        self.out += b'\0' * (-len(self.out) % 4)
        self.out += data
        self.out += b'\0' * (-len(self.out) % 4)

    def finish(self):
        self.add('TRAILER!!!', 0)
        return bytes(self.out)


def main():
    busybox, moddir, out = sys.argv[1:4]
    c = Cpio()
    for d in ('bin', 'lib', 'dev', 'proc', 'sys', 'tmp'):
        c.add(d, 0o40755)
    c.add('dev/console', 0o20600)  # char device, rdev not needed with devtmpfs
    c.add('bin/busybox', 0o100755, open(busybox, 'rb').read())
    c.add('init', 0o100755, INIT.encode())
    for m in ('hid', 'usbhid', 'hid-generic'):
        c.add(f'lib/{m}.ko', 0o100644, open(os.path.join(moddir, f'{m}.ko'), 'rb').read())
    with gzip.open(out, 'wb') as f:
        f.write(c.finish())
    print(f'wrote {out}')


if __name__ == '__main__':
    main()
