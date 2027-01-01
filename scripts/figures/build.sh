#!/usr/bin/env bash
# Run from the repo root with ~/asic/env.sh active.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/tools:${PYTHONPATH:-}:$HOME/.cache/cham-figures"
final=${FIGURES_FINAL:-$HOME/build/chameleon/runs/wokwi/final}
lyp=${FIGURES_LYP:-$HOME/asic/pdk/ihp-sg13cmos5l/libs.tech/klayout/tech/sg13cmos5l.lyp}
klayout=${FIGURES_KLAYOUT:-$HOME/asic/precheck-venv/bin/python}
if ! git rev-parse --git-dir >/dev/null 2>&1 && command -v git.exe >/dev/null; then
    export FIGURES_GIT=git.exe
fi

mkdir -p docs/images
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cp scripts/figures/{engine,lane,pin}.svg docs/images/
python scripts/figures/charts.py "$final"
python scripts/figures/history.py
python scripts/figures/byte_to_code.py
python scripts/figures/who_computed.py
"$klayout" scripts/render_gds.py "$final"/gds/*.gds "$tmp/layout.png" "$lyp" 1600
python scripts/figures/diagrams.py "$tmp/layout.png"
bash scripts/figures/capture.sh "$tmp"
python scripts/figures/wave.py "$tmp"
