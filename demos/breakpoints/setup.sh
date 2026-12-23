# Sourced by run.sh here, in demos/serial-break and in demos/usb-break: builds
# the simulated board into $B and finds a kernel. Sets KERNEL and MODULES.
HARNESS="${HARNESS:-$ROOT/demos/breakpoints/harness.cpp}"
if [ ! -x "$B/obj/V$TOP" ] || [ -n "$(find "$HARNESS" "$ROOT/src/chameleon.v" -newer "$B/obj/V$TOP")" ]; then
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
