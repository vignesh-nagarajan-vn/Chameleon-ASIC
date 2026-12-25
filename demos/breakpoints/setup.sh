# Sourced by run.sh here, in demos/serial-break and in demos/usb-break: builds
# the simulated board into $B and finds a kernel. Sets KERNEL and MODULES.
# First it looks for what the demo needs, so that nothing fails half-way.
lack() { echo "$(basename "$0"): $1" >&2; exit 2; }
if [ "${KERNEL:-}" != none ]; then
  for tool in "${QEMU:-qemu-system-x86_64}" busybox zstd verilator make "${GDB:-gdb}" "${PYTHON:-python3}"; do
    command -v "$tool" > /dev/null || lack "$tool is not installed. On Ubuntu:
  sudo apt install qemu-system-x86 busybox-static zstd verilator g++ make gdb python3-venv"
  done
  if ldd "$(command -v busybox)" 2>/dev/null | grep -q '=>'; then
    lack "this busybox needs shared libraries, which the guest does not have. On Ubuntu:
  sudo apt install busybox-static"
  fi
  "${PYTHON:-python3}" -c 'import sigrokdecode' 2>/dev/null || lack "${PYTHON:-python3} has no pysigrok, which judges the run:
  python3 -m venv ~/chameleon-venv
  ~/chameleon-venv/bin/pip install \$(grep ^pysigrok test/requirements.txt)
  PYTHON=~/chameleon-venv/bin/python bash $0"
fi
HARNESS="${HARNESS:-$ROOT/demos/breakpoints/harness.cpp}"
if [ ! -x "$B/obj/V$TOP" ] || [ -n "$(find "$HARNESS" "$ROOT/demos/breakpoints/devices.h" "$ROOT/src/chameleon.v" -newer "$B/obj/V$TOP")" ]; then
  echo "build: verilating the chip"
  verilator --cc --exe --build -j "$(nproc)" -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module $TOP -Mdir "$B/obj" -CFLAGS "-O2" \
    "$ROOT/src/chameleon.v" "$ROOT/demos/jtag-gdb/rtl/sram_macro.v" "$HARNESS" \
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
