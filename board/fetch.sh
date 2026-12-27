#!/usr/bin/env bash
# Gets what the virtual board needs from others, by version and checksum, into board/build:
#   firmware.uf2   MicroPython with Tiny Tapeout's SDK for the RP2040 boards (LGPL 2.1, MIT)
#   rp2040js.mjs   the emulator (MIT), bundled into one file
#   rom.bin        the boot ROM (BSD), without its float library, see rom.mjs
#   licences.txt   their licences
# Nothing of it is in the repository.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
[ "$(cat build/fetched 2>/dev/null)" = "$(sha256sum < fetch.sh)$(sha256sum < rom.mjs)" ] && exit 0
work=$(mktemp -d "${TMPDIR:-/tmp}/chameleon-fetch.XXXXXXXX")
trap 'rm -rf -- "${work:?}"' EXIT
get() { # sha256 url name
  curl -fsSL --retry 3 -o "$work/$3" "$2"
  echo "$1  $work/$3" | sha256sum -c --quiet
}
FIRMWARE=https://github.com/TinyTapeout/tt-micropython-firmware
get 600af466bcafc315fe5414677e442207302be4a0b49f2e8d4388e3519d3dcac3 \
  $FIRMWARE/releases/download/v2.0.4/tt-demo-rp2040-v2.0.4.uf2 firmware.uf2
get da6786cb2e84a9e8006d611d048f77dc0212b40807e62b5b2f2a861aa2f64b3f \
  https://registry.npmjs.org/rp2040js/-/rp2040js-1.4.4.tgz rp2040js.tgz
get 99f8a1f813ce3aa9415884de3fb6c5b962d3c6fa0394b05413ad3c7b3c39ec62 \
  https://raw.githubusercontent.com/wokwi/rp2040js/v1.4.4/demo/bootrom.ts bootrom.ts
get 9573bb2233aab0f9ea7647d5cca9726113cc1768de61d66b17267f4db84488f6 \
  https://registry.npmjs.org/@esbuild/linux-x64/-/linux-x64-0.28.2.tgz esbuild.tgz
get 69f1e3f7bd45c28982b321076f6065bc6a37eaafeaf3b0c241611cec8a932555 \
  https://raw.githubusercontent.com/raspberrypi/pico-bootrom-rp2040/ef22cd8ede5bc007f81d7f2416b48db90f313434/LICENSE.TXT rom.txt
get 20c17d8b8c48a600800dfd14f95d5cb9ff47066a9641ddeab48dc54aec96e331 \
  https://raw.githubusercontent.com/TinyTapeout/tt-micropython-firmware/v2.0.4/LICENSE sdk.txt
get 74111c31aa66f05e5dbd3f9f303653dfda1aa85b8525941afb115e62e3f3d18a \
  https://raw.githubusercontent.com/micropython/micropython/v1.24.0/LICENSE micropython.txt
mkdir "$work/rp2040js" "$work/esbuild"
tar xzf "$work/rp2040js.tgz" -C "$work/rp2040js" --strip-components 1
tar xzf "$work/esbuild.tgz" -C "$work/esbuild" --strip-components 1
# Without its warnings on the console: the firmware asks for the mailbox of a second core, which is not there.
"$work/esbuild/bin/esbuild" "$work/rp2040js/dist/esm/index.js" --bundle --minify --format=esm \
  --define:console.warn=quiet '--banner:js=const quiet = () => {};' \
  --log-level=warning --outfile="$work/rp2040js.mjs"
node rom.mjs "$work/bootrom.ts" "$work/rom.bin"
{
  echo "The virtual board runs software of others."
  echo
  echo "== Tiny Tapeout MicroPython SDK v2.0.4, $FIRMWARE/tree/v2.0.4"
  echo "   The file firmware.uf2 is the release as published. Its source is at that address."
  echo; cat "$work/sdk.txt"
  echo; echo "== MicroPython v1.24.0, https://github.com/micropython/micropython (inside the same file)"
  echo; cat "$work/micropython.txt"
  echo; echo "== rp2040js 1.4.4, https://github.com/wokwi/rp2040js"
  echo; cat "$work/rp2040js/LICENSE"
  echo; echo "== RP2040 boot ROM, https://github.com/raspberrypi/pico-bootrom-rp2040"
  echo "   Without mufplib.S and mufplib-double.S: board/rom.mjs takes them out."
  echo; cat "$work/rom.txt"
} > "$work/licences.txt"
mv "$work"/{firmware.uf2,rp2040js.mjs,rom.bin,licences.txt} build/
echo "$(sha256sum < fetch.sh)$(sha256sum < rom.mjs)" > build/fetched
