#!/usr/bin/env bash
# Use the unpacked Ubuntu packages on the owner's WSL installation.
set -euo pipefail
base="${G5_QEMU:-$HOME/asic/g5-qemu}"
q="$base/root/usr"
k="$base/root2"
export PATH="$k/usr/bin:$q/bin:$PATH"
export LD_LIBRARY_PATH="$q/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export QEMU_MODULE_DIR="$q/lib/x86_64-linux-gnu/qemu"
export KERNEL="$k/boot/vmlinuz-7.0.0-14-generic"
export MODULES="$k/usr/lib/modules/7.0.0-14-generic"
exec bash "$(dirname "$0")/run.sh" -L "$q/share/qemu" -L "$q/share/seabios" "$@"
