"""The public draw: derives the order of docs/draw/pool.txt from one drand round.

    python docs/draw/draw.py --fetch   # get the round, save beacon.json and order.txt
    python docs/draw/draw.py           # derive the order again from beacon.json
    python docs/draw/draw.py --check   # the same, and compare with order.txt
    python docs/draw/draw.py --wait    # for CI: show that the round does not
                                       # exist yet, wait for it, print the order

Order: ascending SHA-256 of the UTF-8 string randomness + sigrok id, with the
randomness as 64 lower-case hex digits, as the beacon prints it. The rules are
in README.md. Standard library only.
"""
import datetime
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CHAIN = '52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971'   # quicknet
GENESIS, PERIOD = 1692803367, 3         # https://api.drand.sh/<chain>/info
ROUND = 35139932
RELAYS = ('https://api.drand.sh', 'https://api3.drand.sh', 'https://drand.cloudflare.com')


def when(number):
    """The time at which the beacon signs a round."""
    return datetime.datetime.fromtimestamp(GENESIS + (number - 1) * PERIOD,
                                           datetime.timezone.utc)


def pool():
    """[(sigrok id, group, round-one class, name)] of the IN lines."""
    with open(os.path.join(HERE, 'pool.txt'), encoding='utf-8') as f:
        rows = [[c.strip() for c in line.split(' | ')] for line in f if line.startswith('IN | ')]
    return [tuple(r[1:]) for r in rows]


def order(randomness, ids):
    return sorted(ids, key=lambda i: hashlib.sha256((randomness + i).encode()).hexdigest())


def get(relay):
    """The round from one relay, or the HTTP error it answers with."""
    url = f'{relay}/{CHAIN}/public/{ROUND}'
    request = urllib.request.Request(url, headers={'User-Agent': 'curl/8'})
    try:
        with urllib.request.urlopen(request, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return 'HTTP %d' % e.code
    except OSError as e:
        return 'no answer (%s)' % type(e).__name__


def valid(beacon):
    """The randomness is the SHA-256 of the signature (drand's definition)."""
    assert beacon['round'] == ROUND, 'wrong round'
    digest = hashlib.sha256(bytes.fromhex(beacon['signature'])).hexdigest()
    assert beacon['randomness'] == digest, 'randomness is not SHA-256(signature)'
    return beacon


def fetch():
    """The round, equal at every relay that has it."""
    answers = {relay: get(relay) for relay in RELAYS}
    good = {r: valid(a) for r, a in answers.items() if isinstance(a, dict)}
    for relay, a in answers.items():
        print(relay, a if isinstance(a, str) else a['randomness'])
    assert len({b['randomness'] for b in good.values()}) <= 1, 'relays disagree'
    return next(iter(good.values()), None)


def lines(beacon):
    rows = {r[0]: r for r in pool()}
    out = [f'# drand quicknet round {ROUND}, {when(ROUND):%Y-%m-%d %H:%M:%S} UTC',
           f"# randomness {beacon['randomness']}",
           '# n | sigrok id | group | round-one class | name | SHA-256(randomness + sigrok id)']
    for n, i in enumerate(order(beacon['randomness'], rows), 1):
        key = hashlib.sha256((beacon['randomness'] + i).encode()).hexdigest()
        out.append(' | '.join((str(n),) + rows[i] + (key,)))
    return '\n'.join(out) + '\n'


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def main(arg):
    saved = os.path.join(HERE, 'beacon.json')
    listed = os.path.join(HERE, 'order.txt')
    if arg == '--wait':
        print(f'now {now():%Y-%m-%d %H:%M:%S} UTC, round {ROUND} is due at '
              f'{when(ROUND):%Y-%m-%d %H:%M:%S} UTC', flush=True)
        if fetch() is None:
            print('the round does not exist yet', flush=True)
        while (left := (when(ROUND) - now()).total_seconds() + 10) > 0:
            time.sleep(min(left, 60))
        print(f'now {now():%Y-%m-%d %H:%M:%S} UTC')
    if arg in ('--wait', '--fetch'):
        beacon = fetch()
        if beacon is None:
            sys.exit('no relay has the round')
        if arg == '--fetch':
            with open(saved, 'w', newline='\n') as f:
                json.dump(beacon, f, indent=1)
                f.write('\n')
            with open(listed, 'w', encoding='utf-8', newline='\n') as f:
                f.write(lines(beacon))
    else:
        with open(saved) as f:
            beacon = valid(json.load(f))
    text = lines(beacon)
    if arg == '--check':
        with open(listed, encoding='utf-8') as f:
            if f.read() != text:
                sys.exit('order.txt is not the order of this round')
    print(text, end='')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '')
