#!/usr/bin/env bash
# Render the visual assets for the video into demos/video/out/ (ignored by
# git). Each part can run alone:
#   scripts/video/render.sh quickstart|h1|h2|h4|h5|code|playground|readme|pages|die|figures
# No argument runs them all, one after the other. The demos run for real and
# are recorded; the terminal clips show their speed-up in the corner.
# Run h1, h2, h4 and code once before, so that the clip does not show the build.
# pages films the pages on GitHub, so push first. assemble.py makes the video.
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
    quickstart) record quickstart 5 'python3 scripts/quickstart.py' python3 scripts/quickstart.py ;;
    h1) record h1 9 'Linux enumerates the chip as a USB keyboard' bash demos/usb/qemu/run.sh ;;
    h2) record h2 12 'GDB debugs a RISC-V core through the chip' bash demos/jtag-gdb/run.sh ;;
    h4) record h4 8 'Linux pings the chip over 10BASE-T' bash demos/ping/run.sh ;;
    code) record code 12 'From a byte on the wire to the line of C' bash demos/wire-to-code/run.sh session ;;
    h5)
      python3 scripts/video/split.py "$out/h5.json"
      node scripts/video/split.cjs "$out/h5.json" "$out/h5.webm"
      SCENE=reverse python3 scripts/video/split.py "$out/reverse.json"
      node scripts/video/split.cjs "$out/reverse.json" "$out/reverse.webm"
      SCENE=monitor python3 scripts/video/split.py "$out/monitor.json"
      node scripts/video/split.cjs "$out/monitor.json" "$out/monitor.webm" 'Linux asks the monitor for its name' 2.5 ;;
    playground) node scripts/video/playground.cjs "$out" ${PLAYGROUND_URL:-} ;;
    readme)     # the animations of README.md (monitor.webm, part h5) and of the demo's page (wire.webm, part playground)
      ffmpeg -y -loglevel error -i "$out/monitor.webm" -loop 0 -vf "fps=8,scale=1200:-1:flags=lanczos,\
split[a][b];[a]palettegen=max_colors=32[p];[b][p]paletteuse=dither=none" docs/images/monitor.gif
      ffmpeg -y -loglevel error -ss 1.2 -i "$out/wire.webm" -loop 0 -vf "crop=1800:1020:60:60,fps=12,\
scale=1100:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=32[p];[b][p]paletteuse=dither=none" \
        docs/images/breakpoint.gif ;;
    pages)
      local docs=https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/main/docs
      node scripts/video/page.cjs $docs/ai-log.md "$out/page-ailog.webm" 20 V-36 V-42
      node scripts/video/page.cjs $docs/evidence.md "$out/page-evidence.webm" 12 'Does not check' ;;
    die) python3 scripts/render_gds.py "${GDS:?set GDS to a .gds file}" "$out/die.png" "${LYP:-}" 3840 ;;
    figures)
      for name in breakpoint serial usb chameleon-block lane engine judges verification sealed timeline trace-usb trace-can trace-i2c wire-to-code; do
        node scripts/video/still.cjs "docs/images/$name.svg" "$out/$name.png"
      done
      for name in problem pause; do     # the opening, drawn for the video only
        node scripts/video/still.cjs "demos/video/cards/$name.svg" "$out/$name.png"
      done ;;
    *) echo "unknown part $1" >&2; return 1 ;;
  esac
}

for p in "${@:-quickstart h1 h2 h4 h5 code playground readme pages die figures}"; do
  for q in $p; do part "$q"; done
done
ls -l "$out"
