#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
build=$(mktemp -d "${TMPDIR:-/tmp}/chameleon-h3.XXXXXXXX")
trap 'rm -rf -- "$build"' EXIT
cp hw/dune-project playground/{js_backend.ml,to_js.ml,replay.ml,fuzz.ml,dune} "$build/"
cp -R hw/src "$build/src"
(cd "$build" && unset DUNE_BUILD_DIR && dune build --profile release ./to_js.exe ./replay.exe ./fuzz.exe)
mkdir -p playground/dist playground/.build
"$build/_build/default/to_js.exe" > playground/dist/chip.js
install -m 755 "$build/_build/default/replay.exe" playground/.build/replay
install -m 755 "$build/_build/default/fuzz.exe" playground/.build/fuzz
PYTHONPATH=tools:playground python3 playground/firmware.py
cp playground/simulate.mjs playground/host.mjs playground/decode.mjs playground/examples.mjs playground/wire.mjs playground/serial.mjs \
  playground/{asm,job,edits,signals,try,replay,sheet,invent,translate,devices,die,die_decode}.mjs playground/devices.json playground/web/* playground/dist/
rm -rf playground/dist/die && mkdir playground/dist/die && cp playground/die/*.bin playground/dist/die/
cp docs/logo.svg playground/dist/logo.svg
cp scripts/figures/breakpoint.json playground/dist/run.json

# The virtual board (playground/board/, board/). It needs others' software from the network,
# checked by its checksums, and mpremote. Without them the rest of the site still builds.
rm -rf playground/dist/board
if [ -n "${CI:-}" ]; then python3 -c "import mpremote" 2>/dev/null || python3 -m pip install -q mpremote==1.29.0; fi
if board/fetch.sh && board/build.sh && python3 board/image.py playground/dist/board; then :
elif [ -n "${CI:-}" ]; then exit 1
else echo "playground/build.sh: the site is built without the virtual board" >&2; fi
