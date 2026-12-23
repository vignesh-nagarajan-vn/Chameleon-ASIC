#!/usr/bin/env bash
# Render the visual assets for the video into demos/video/out/ (ignored by
# git). Each part can run alone:
#   scripts/video/render.sh quickstart|h1|h2|h4|h5|playground|die|figures
# No argument runs them all, one after the other. The demos run for real and
# are recorded; the terminal clips show their speed-up in the corner.
# die needs GDS=<path to a .gds> and the KLayout Python module.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
out="$PWD/demos/video/out"
mkdir -p "$out"

record() { # name, seconds, title, command...
  local name=$1 seconds=$2 title=$3
  shift 3
  python3 scripts/video/record.py "$out/$name.cast" -- "$@"
  node scripts/video/terminal.cjs "$out/$name.cast" "$out/$name.webm" "$seconds" "$title"
}

part() {
  case $1 in
    quickstart) record quickstart 8 'python3 scripts/quickstart.py' python3 scripts/quickstart.py ;;
    h1) record h1 20 'H1: Linux enumerates Chameleon as a USB keyboard' bash demos/usb/qemu/run.sh ;;
    h2) record h2 25 'H2: GDB debugs a RISC-V core through Chameleon' bash demos/jtag-gdb/run.sh ;;
    h4) record h4 8 'H4: Linux pings the chip over 10BASE-T' bash demos/ping/run.sh ;;
    h5)
      python3 scripts/video/split.py "$out/h5.json"
      node scripts/video/split.cjs "$out/h5.json" "$out/h5.webm" ;;
    playground) node scripts/video/playground.cjs "$out" ${PLAYGROUND_URL:-} ;;
    die) python3 scripts/render_gds.py "${GDS:?set GDS to a .gds file}" "$out/die.png" "${LYP:-}" 3840 ;;
    figures)
      for name in breakpoint chameleon-block lane engine judges verification timeline trace-usb trace-can trace-i2c; do
        node scripts/video/still.cjs "docs/images/$name.svg" "$out/$name.png"
      done ;;
    *) echo "unknown part $1" >&2; return 1 ;;
  esac
}

for p in "${@:-quickstart h1 h2 h4 h5 playground die figures}"; do
  for q in $p; do part "$q"; done
done
ls -l "$out"
