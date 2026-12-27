#!/usr/bin/env python3
"""Puts the board's web page together: python3 board/image.py OUT

The flash of the board as it is after step 1 of bringup/README.md, with the files that the
real mpremote copied (flash.gz), the commands of steps 2 and 4 as the page types them
(steps.json), the emulator, the chip, a script and a reader for every protocol (p/), and the
licences. Needs board/build.sh and
board/fetch.sh first, node, and mpremote."""
import gzip
import json
import shutil
import sys
import tempfile
from pathlib import Path

import protocols
from check import HERE, ROOT, README, block, example, install, uart_code

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as folder:
    flash = Path(folder, 'flash.bin')
    print(install(str(flash)))
    data = flash.read_bytes().rstrip(b'\xff')
(out / 'flash.gz').write_bytes(gzip.compress(data, 9, mtime=0))
(out / 'steps.json').write_text(json.dumps({
    'selftest': block(2), 'uart': uart_code(), 'thermometer': example('thermometer'), 'stopbus': example('stopbus'), 'strip': example('strip'),
    'start': block(2).rsplit('\n', 2)[0] + '\n'}))
protocols.main(str(out / 'p'))
build = Path(HERE, 'build')
for name in ('chip.mjs', 'rp2040js.mjs', 'rom.bin', 'licences.txt'):
    shutil.copy2(build / name, out / name)
for name in ('board.mjs', 'burst.mjs', 'header.mjs', 'rom.mjs'):
    shutil.copy2(Path(HERE, name), out / name)
page = Path(ROOT, 'playground', 'board')
for name in ('index.html', 'board.css', 'board.js', 'terminal.mjs', 'worker.js'):
    shutil.copy2(page / name, out / name)
heavy = sum((out / n).stat().st_size for n in ('flash.gz', 'chip.mjs', 'rp2040js.mjs', 'rom.bin'))
index = (out / 'index.html').read_text(encoding='utf-8')
assert index.count('<!-- size -->') == 1
(out / 'index.html').write_text(index.replace('<!-- size -->', '%.1f MB' % (heavy / 1e6)), encoding='utf-8')
print('%s: the board, %.1f MB' % (out, heavy / 1e6))
