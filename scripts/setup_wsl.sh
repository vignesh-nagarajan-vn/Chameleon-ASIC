#!/usr/bin/env bash
# One-time toolchain setup for Chameleon inside WSL. Needs no sudo.
#
# Everything lands under ~/asic:
#   bin/micromamba   user-space package manager (system libraries, Python)
#   sys/             conda-forge prefix: python 3.12, gmp, libffi, zlib, m4, pkg-config
#   tools/oss-cad-suite  Yosys, SymbiYosys, Icarus, Verilator, solvers
#   venv/            Python venv for cocotb, the toolchain and tt-support-tools
#   opam/            OCaml switch "chameleon" with Hardcaml
#   env.sh           sourced by every script in scripts/
#
# Safe to rerun: each step skips work that is already done.
# Usage (from Windows): wsl.exe -d Ubuntu bash -lc "bash ~/chameleon/scripts/setup_wsl.sh"
set -eu

ASIC="$HOME/asic"
OCAML_VERSION="${OCAML_VERSION:-5.3.0}"
mkdir -p "$ASIC/bin" "$ASIC/tools"
log() { printf '\n== %s ==\n' "$*"; }

# Repo location without resolving symlinks (the real path has spaces).
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -L)"

log "Space-free symlink ~/chameleon"
if [ ! -e "$HOME/chameleon" ]; then
  ln -s "$REPO" "$HOME/chameleon"
fi
ls -ld "$HOME/chameleon"

log "micromamba and system libraries"
if [ ! -x "$ASIC/bin/micromamba" ]; then
  curl -Ls https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xj -C "$ASIC" bin/micromamba
fi
MM="$ASIC/bin/micromamba"
export MAMBA_ROOT_PREFIX="$ASIC/mamba"
if [ ! -x "$ASIC/sys/bin/python3" ]; then
  "$MM" create -y -p "$ASIC/sys" -c conda-forge \
    python=3.12 gmp libffi zlib m4 pkg-config unzip iverilog libusb
fi
# cocotb needs an Icarus that loads our Python. OSS CAD Suite's vvp wrapper
# forces PYTHONHOME to its bundled Python, so link conda-forge's Icarus first.
for t in iverilog vvp; do ln -sf "$ASIC/sys/bin/$t" "$ASIC/bin/$t"; done
if [ ! -x "$ASIC/sys/bin/sigrok-cli" ]; then
  "$MM" install -y -p "$ASIC/sys" -c conda-forge sigrok-cli \
    || echo "WARN: sigrok-cli not available from conda-forge; see the AppImage fallback below"
fi

log "OSS CAD Suite"
if [ ! -x "$ASIC/tools/oss-cad-suite/bin/yosys" ]; then
  URL="$(curl -s https://api.github.com/repos/YosysHQ/oss-cad-suite-build/releases/latest \
    | "$ASIC/sys/bin/python3" -c 'import json,sys; r=json.load(sys.stdin); print([a["browser_download_url"] for a in r["assets"] if "linux-x64" in a["name"] and a["name"].endswith(".tgz")][0])')"
  echo "$URL"
  curl -L -o "$ASIC/tools/oss-cad-suite.tgz" "$URL"
  tar -xzf "$ASIC/tools/oss-cad-suite.tgz" -C "$ASIC/tools"
  rm "$ASIC/tools/oss-cad-suite.tgz"
fi

log "sigrok-cli fallback (AppImage, extracted, no FUSE needed)"
if [ ! -x "$ASIC/sys/bin/sigrok-cli" ] && ! grep -qs LD_LIBRARY_PATH "$ASIC/bin/sigrok-cli"; then
  mkdir -p "$ASIC/tools/sigrok" && cd "$ASIC/tools/sigrok"
  curl -L -o sigrok-cli.AppImage \
    "https://sigrok.org/download/binary/sigrok-cli/sigrok-cli-0.7.2-x86_64.AppImage" || true
  if head -c 4 sigrok-cli.AppImage | grep -q ELF; then
    chmod +x sigrok-cli.AppImage
    ./sigrok-cli.AppImage --appimage-extract >/dev/null 2>&1 || true
    if [ -x squashfs-root/AppRun ]; then
      # Wrapper rather than a link: the AppImage needs libusb from ~/asic/sys,
      # and LD_LIBRARY_PATH must not leak into other tools.
      rm -f "$ASIC/bin/sigrok-cli"
      printf '#!/bin/sh\nLD_LIBRARY_PATH="%s" exec "%s" "$@"\n' \
        "$ASIC/sys/lib" "$ASIC/tools/sigrok/squashfs-root/AppRun" > "$ASIC/bin/sigrok-cli"
      chmod +x "$ASIC/bin/sigrok-cli"
    fi
  fi
  cd "$REPO"
fi

log "Python venv"
if [ ! -x "$ASIC/venv/bin/python" ]; then
  "$ASIC/sys/bin/python3" -m venv "$ASIC/venv"
fi
"$ASIC/venv/bin/pip" install -q --upgrade pip
"$ASIC/venv/bin/pip" install -q cocotb pytest hypothesis pyyaml numpy
"$ASIC/venv/bin/pip" install -q cocotbext-uart cocotbext-spi cocotbext-i2c \
  || echo "WARN: some cocotbext packages failed; tests use in-house bus models instead"

log "opam and OCaml $OCAML_VERSION"
if [ ! -x "$ASIC/bin/opam" ]; then
  URL="$(curl -s https://api.github.com/repos/ocaml/opam/releases/latest \
    | "$ASIC/sys/bin/python3" -c 'import json,sys; r=json.load(sys.stdin); print([a["browser_download_url"] for a in r["assets"] if a["name"].endswith("-x86_64-linux")][0])')"
  echo "$URL"
  curl -L -o "$ASIC/bin/opam" "$URL"
  chmod +x "$ASIC/bin/opam"
fi
export OPAMROOT="$ASIC/opam"
export OPAMYES=1 OPAMCONFIRMLEVEL=unsafe-yes
# conda-forge headers and libraries for C stubs (zarith needs gmp).
# LD_RUN_PATH embeds the library path into executables, so no LD_LIBRARY_PATH is needed.
export PATH="$ASIC/bin:$PATH:$ASIC/sys/bin"
export CPATH="$ASIC/sys/include" LIBRARY_PATH="$ASIC/sys/lib" LD_RUN_PATH="$ASIC/sys/lib"
export PKG_CONFIG_PATH="$ASIC/sys/lib/pkgconfig"
if [ ! -d "$OPAMROOT" ]; then
  opam init --bare --disable-sandboxing --no-setup
fi
opam option --global depext=false
if ! opam switch list --short | grep -qx chameleon; then
  opam switch create chameleon "ocaml-base-compiler.$OCAML_VERSION"
fi
eval "$(opam env --switch=chameleon --set-switch)"
opam install dune core core_unix ppx_jane ppx_expect hardcaml hardcaml_waveterm ppx_hardcaml
for p in hardcaml_circuits hardcaml_verify ocamlformat; do
  opam install "$p" || echo "WARN: optional package $p failed to install"
done

log "env.sh"
cat > "$ASIC/env.sh" <<'EOF'
# Chameleon environment. Sourced by every script in scripts/.
ASIC="$HOME/asic"
export PATH="$ASIC/bin:$ASIC/tools/oss-cad-suite/bin:$PATH:$ASIC/sys/bin"
source "$ASIC/venv/bin/activate"
export OPAMROOT="$ASIC/opam"
eval "$(opam env --switch=chameleon --set-switch)"
export CPATH="$ASIC/sys/include" LIBRARY_PATH="$ASIC/sys/lib" LD_RUN_PATH="$ASIC/sys/lib"
export PKG_CONFIG_PATH="$ASIC/sys/lib/pkgconfig"
export PDK_ROOT="$ASIC/pdk"
export PDK=ihp-sg13cmos5l
EOF

log "Smoke test"
source "$ASIC/env.sh"
yosys -V
sby --help >/dev/null && echo "sby ok"
(iverilog -V 2>&1 || true) | head -1
verilator --version
(sigrok-cli --version 2>&1 | head -1) || echo "sigrok-cli missing"
dune --version
opam list --installed --short hardcaml || echo "hardcaml missing"
python -c "import cocotb; print('cocotb', cocotb.__version__)"
echo "SETUP DONE"
