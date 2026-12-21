# Sourced by every script: loads ~/asic/env.sh and moves to the repo through
# the space-free symlink. Never resolve the symlink (no realpath, no pwd -P).
if [ -f "$HOME/asic/env.sh" ]; then
  # shellcheck disable=SC1091
  source "$HOME/asic/env.sh"
fi
# Without the WSL symlink (a cloud session, CI), use this checkout.
if [ -z "${CHAMELEON:-}" ] && [ ! -d "$HOME/chameleon" ]; then
  CHAMELEON="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fi
CHAMELEON="${CHAMELEON:-$HOME/chameleon}"
cd "$CHAMELEON"
# dune cannot open its RPC socket on the Windows drive (/mnt/c), and builds are
# faster on the Linux filesystem, so keep the build directory there.
export DUNE_BUILD_DIR="${DUNE_BUILD_DIR:-$HOME/.cache/chameleon/_build}"
mkdir -p "$(dirname "$DUNE_BUILD_DIR")"
