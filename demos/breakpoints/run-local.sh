#!/usr/bin/env bash
# run.sh with the unpacked Ubuntu packages on the owner's WSL installation.
set -euo pipefail
base="${G5_QEMU:-$HOME/asic/g5-qemu}"
q="$base/root/usr"
k="$base/root2"
export PATH="$k/usr/bin:$PATH"
export QEMU="$(dirname "$0")/build/qemu"
mkdir -p "$(dirname "$QEMU")"
cat > "$QEMU" <<EOF
#!/bin/sh
export LD_LIBRARY_PATH="$q/lib/x86_64-linux-gnu" QEMU_MODULE_DIR="$q/lib/x86_64-linux-gnu/qemu"
exec "$q/bin/qemu-system-x86_64" "\$@"
EOF
chmod +x "$QEMU"
export KERNEL="$k/boot/vmlinuz-7.0.0-14-generic"
export MODULES="$k/usr/lib/modules/7.0.0-14-generic"
exec bash "${RUN:-$(dirname "$0")/run.sh}" -L "$q/share/qemu" -L "$q/share/seabios" "$@"
