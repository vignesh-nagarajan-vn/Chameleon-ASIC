#!/usr/bin/env bash
# The website without the parts that need OCaml or the network, for a look at the layout: site.sh FOLDER
# Needs playground/requirements.txt. The demos that run the chip do not work in it.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
dist=$(mktemp -d)
trap 'rm -rf "$dist"' EXIT
mkdir -p "$dist/die"
cp "$root"/playground/web/* "$root"/playground/*.mjs "$root"/playground/devices.json "$dist/"
cp "$root"/playground/die/*.bin "$dist/die/"
cp "$root/docs/logo.svg" "$dist/logo.svg"
cp "$root/scripts/figures/breakpoint.json" "$dist/run.json"
python3 "$root/playground/site.py" "$1" "$dist"
