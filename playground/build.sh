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
  playground/{asm,job,edits,signals,try,replay,sheet,invent,translate,devices}.mjs playground/devices.json playground/web/* playground/dist/
cp docs/logo.svg playground/dist/logo.svg
cp scripts/figures/breakpoint.json playground/dist/run.json
