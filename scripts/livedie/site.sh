#!/usr/bin/env bash
# The website without the parts that need OCaml or the network, for a look at the layout: site.sh FOLDER
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$1/die"
cp "$root"/playground/web/* "$root"/playground/*.mjs "$root"/playground/devices.json "$1/"
cp "$root"/playground/die/*.bin "$1/die/"
cp "$root/docs/logo.svg" "$1/logo.svg"
cp "$root/scripts/figures/breakpoint.json" "$1/run.json"
