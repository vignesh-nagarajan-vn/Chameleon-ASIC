#!/usr/bin/env bash
# Toolchain for a Claude Code cloud session (Ubuntu 24.04, root, apt and
# PyPI reachable). The owner's machine uses scripts/setup_wsl.sh instead.
#
# What runs after this: cocotb chip tests (Icarus), Python tests with the
# sigrok oracle, Verilator lint, the H1 demo (demos/usb, QEMU included).
# What does not yet: Hardcaml. opam fetches Jane Street packages from
# github.com/janestreet/*, and a cloud session reaches only the GitHub
# repositories attached to it, so `dune build`, the expect tests, lockstep
# and formal stay on the owner's machine and in CI for now. Run
#   CHAMELEON_NO_OCAML=1 scripts/check.sh
# for every step that does not need OCaml.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q iverilog verilator yosys qemu-system-x86 busybox-static zstd cpio \
  libgmp-dev pkg-config opam
pip install -q -r test/requirements.txt hypothesis

if [ "${WITH_OCAML:-0}" = 1 ]; then
  # Best effort: needs github.com/janestreet/* and erratique.ch.
  opam init -y --bare --disable-sandboxing default git+https://github.com/ocaml/opam-repository.git
  opam switch create chameleon ocaml-base-compiler.5.3.0 -y || true
  opam install -y --switch=chameleon dune core core_unix ppx_jane ppx_expect hardcaml \
    hardcaml_waveterm ppx_hardcaml || echo "WARN: Hardcaml did not install (see the header)"
fi
iverilog -V 2>&1 | head -1
verilator --version
python3 -c "import cocotb, sigrokdecode, hypothesis; print('cocotb', cocotb.__version__)"
