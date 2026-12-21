#!/usr/bin/env bash
# Toolchain for a Claude Code cloud session (Ubuntu 24.04, root, apt and
# PyPI reachable). The owner's machine uses scripts/setup_wsl.sh instead.
#
# With the opam step it runs everything in scripts/check.sh. opam needs
# opam.ocaml.org on the session's network (the "chameleon-asic" cloud
# environment allows it): the Jane Street sources come from its archive
# cache, because a cloud session reaches only the GitHub repositories
# attached to it. Without OCaml, run
#   CHAMELEON_NO_OCAML=1 scripts/check.sh
# for every step that does not need it.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q iverilog verilator yosys qemu-system-x86 busybox-static zstd cpio \
  libgmp-dev pkg-config opam
pip install -q -r test/requirements.txt hypothesis

if [ "${WITH_OCAML:-1}" = 1 ]; then
  export OPAMYES=1 OPAMROOTISOK=1
  [ -d "${OPAMROOT:-$HOME/.opam}" ] || opam init --bare --disable-sandboxing --no-setup default https://opam.ocaml.org
  opam switch list --short | grep -qx chameleon || opam switch create chameleon ocaml-base-compiler.5.3.0
  opam install --switch=chameleon dune core core_unix ppx_jane ppx_expect hardcaml \
    hardcaml_waveterm ppx_hardcaml
  echo 'eval "$(opam env --switch=chameleon --set-switch)"' > "$HOME/.chameleon-ocaml.sh"
  echo "OCaml: source ~/.chameleon-ocaml.sh before scripts/check.sh"
fi
iverilog -V 2>&1 | head -1
verilator --version
python3 -c "import cocotb, sigrokdecode, hypothesis; print('cocotb', cocotb.__version__)"
