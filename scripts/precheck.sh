#!/usr/bin/env bash
# Tiny Tapeout precheck on the last local harden (run scripts/harden.sh first).
#
# Precheck needs KLayout's Python module (own venv, since it pins numpy) and the
# magic and klayout binaries. Without native installs, those binaries run inside
# the LibreLane image through udocker, like scripts/harden.sh.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

BUILD="${BUILD:-$HOME/build/chameleon}"
cd "$BUILD"
ls runs/wokwi/final/gds/*.gds >/dev/null 2>&1 \
  || { echo "no GDS in $BUILD/runs/wokwi: run scripts/harden.sh" >&2; exit 1; }

# Same layout as CI: GDS, LEF and Verilog side by side in tt_submission/.
./tt/tt_tool.py --create-tt-submission --pdk "$PDK"
gds="$(ls "$BUILD"/tt_submission/*.gds | head -1)"

venv="$HOME/asic/precheck-venv"
if [ ! -x "$venv/bin/python" ]; then
  "$HOME/asic/sys/bin/python3" -m venv "$venv"
  "$venv/bin/pip" install -q -r tt/precheck/requirements.txt
fi

shim="$HOME/asic/udocker-shim-tools"
mkdir -p "$shim"
for tool in magic klayout; do
  command -v "$tool" >/dev/null 2>&1 && continue
  {
    echo '#!/usr/bin/env bash'
    echo "exec udocker --quiet run --nobanner \\"
    echo "  --volume=$BUILD:$BUILD --volume=$PDK_ROOT:$PDK_ROOT \\"
    echo "  --workdir=\"\$PWD\" --env=PDK_ROOT=$PDK_ROOT --env=PDK=$PDK \\"
    echo "  librelane $tool \"\$@\""
  } > "$shim/$tool"
  chmod +x "$shim/$tool"
done
export PATH="$shim:$PATH"

cd tt/precheck
rm -rf reports && mkdir -p reports
"$venv/bin/python" precheck.py --gds "$gds" --tech "$PDK" || true
cat reports/results.md
echo "precheck reports: $BUILD/tt/precheck/reports"
# precheck.py can exit 0 after a failed check, so read the report instead.
if grep -q "Fail" reports/results.md; then
  echo "precheck FAILED" >&2
  exit 1
fi
echo "precheck passed"
