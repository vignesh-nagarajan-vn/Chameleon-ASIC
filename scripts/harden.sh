#!/usr/bin/env bash
# Local LibreLane harden of the Tiny Tapeout design, then warnings and stats.
#
# Uses Docker when a daemon is reachable. Otherwise runs the same LibreLane
# image through udocker, which needs no root and no daemon (decision D-17):
# tt_tool calls "python -m librelane ...", and a "python" shim forwards that
# call into the container. The container keeps the version it was made with:
# run "udocker rm librelane" once after a change of LIBRELANE_VERSION.
#
# Needs git, rsync and the Python packages of tt-support-tools (chevron and
# others in its requirements.txt).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

LIBRELANE_VERSION="${LIBRELANE_VERSION:-3.1.0}"   # tt-gds-action ttihp27a default for sg13cmos5l
IMAGE="ghcr.io/librelane/librelane:$LIBRELANE_VERSION"

command -v rsync >/dev/null || { echo "rsync is missing" >&2; exit 1; }
python3 -c 'import chevron' 2>/dev/null || {
  echo "The Python package chevron is missing (tt-support-tools needs it)" >&2; exit 1; }

# Python's os.getcwd() resolves the ~/chameleon symlink back to the Windows
# path with spaces, which breaks Yosys inside tt_tool. Harden from a copy on
# the Linux filesystem instead (also much faster than /mnt/c).
BUILD="${BUILD:-$HOME/build/chameleon}"
mkdir -p "$BUILD"
# formal/ and sim_build/ hold scratch files that vanish while other checks run.
rsync -a --delete --exclude runs/ --exclude formal/ --exclude sim_build/ ./ "$BUILD/"
cd "$BUILD"
echo "Hardening from $BUILD (results in $BUILD/runs/wokwi)"

[ -d tt ] || git clone -q --depth 1 https://github.com/TinyTapeout/tt-support-tools tt
./tt/tt_tool.py --create-user-config --pdk "$PDK"
[ -s src/user_config.json ] || { echo "create-user-config failed" >&2; exit 1; }

if docker info >/dev/null 2>&1; then
  ./tt/tt_tool.py --harden --pdk "$PDK"
else
  echo "No Docker daemon: hardening through udocker"
  if ! udocker inspect librelane >/dev/null 2>&1; then
    udocker pull "$IMAGE"
    udocker create --name=librelane "$IMAGE"
  fi
  shim="$HOME/asic/udocker-shim"
  mkdir -p "$shim"
  cat > "$shim/python" <<EOF
#!/usr/bin/env bash
exec udocker --quiet run --nobanner \\
  --volume="$BUILD:$BUILD" --volume="$PDK_ROOT:$PDK_ROOT" \\
  --workdir="$BUILD" --env=PDK_ROOT="$PDK_ROOT" --env=PDK="$PDK" \\
  librelane python3 "\$@"
EOF
  chmod +x "$shim/python"
  PATH="$shim:$PATH" ./tt/tt_tool.py --harden --no-docker --pdk "$PDK"
fi

if ! ls runs/wokwi/final/gds/*.gds >/dev/null 2>&1; then
  echo "harden produced no GDS" >&2
  exit 1
fi
./tt/tt_tool.py --print-warnings --pdk "$PDK" || true
./tt/tt_tool.py --print-stats --pdk "$PDK" || true
./tt/tt_tool.py --print-cell-category --pdk "$PDK" || true
