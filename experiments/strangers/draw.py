"""Waits for the round, and sorts the pool. Runs on GitHub's servers."""

import hashlib
import json
import pathlib
import re
import time
import urllib.request

ROUND = 35335412
CHAIN = '52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971'
pool = re.findall(r'^## (\S+)$', (pathlib.Path(__file__).parent / 'pool.md').read_text(), re.M)
due = 1692803367 + 3 * (ROUND - 1)
print('now %d, round %d is due at %d, in %d s' % (time.time(), ROUND, due, due - time.time()), flush=True)
while True:
    time.sleep(max(3, min(60, due + 5 - time.time())))
    try:
        said = json.load(urllib.request.urlopen('https://api.drand.sh/%s/public/%d' % (CHAIN, ROUND), timeout=20))
        break
    except OSError as problem:
        print(problem, flush=True)
print('BEACON ' + json.dumps(said))
for name in sorted(pool, key=lambda name: hashlib.sha256((said['randomness'] + name).encode()).hexdigest()):
    print('ORDER ' + name)
