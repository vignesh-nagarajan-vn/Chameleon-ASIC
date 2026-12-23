#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
build=$(mktemp -d "${TMPDIR:-/tmp}/chameleon-h3.XXXXXXXX")
trap 'rm -rf -- "$build"' EXIT
cp hw/dune-project playground/{chip_js.ml,dune} "$build/"
cp -R hw/src "$build/src"
(cd "$build" && unset DUNE_BUILD_DIR && dune build --profile release chip_js.bc.js)
mkdir -p playground/dist
install -m 644 "$build/_build/default/chip_js.bc.js" playground/dist/chip.js
PYTHONPATH=tools python3 playground/firmware.py
cp playground/simulate.mjs playground/host.mjs playground/decode.mjs playground/examples.mjs playground/web/* playground/dist/
cp docs/logo.svg playground/dist/logo.svg
cp scripts/figures/breakpoint.json playground/dist/run.json
