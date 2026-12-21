"""Open and check the sealed protocol list of blind challenge v2 (D-31,
docs/prereg.md).

    python scripts/prereg.py open <sealed folder>   # once, after rtl-freeze-2
    python scripts/prereg.py check                  # any time after that

`open` refuses to run before the tag `rtl-freeze-2` exists. It copies
`list.txt` and `make_list.py` byte for byte into `docs/prereg/`, then runs
the check. `check` confirms that:

1. the SHA-256 of `docs/prereg/list.txt` is the one committed in
   `docs/prereg.md` before the opening;
2. each listed protocol's sort key is SHA-256(salt + sigrok id), the keys
   ascend, and the rows are numbered 1 to n;
3. the listed protocols are exactly the catalogue entries classed `I`, and
   every class is `I` or a defined exclusion code;
4. the classes cover the whole decoder catalogue, when `sigrokdecode` and
   the decoders are installed (the test venv has them).

This file holds no list content. It prints the list in order on success.
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PREREG = os.path.join(ROOT, 'docs', 'prereg.md')
OPENED = os.path.join(ROOT, 'docs', 'prereg')
TAG = 'rtl-freeze-2'


def sealed_hash(prereg_text):
    """The SHA-256 line committed in docs/prereg.md."""
    found = re.findall(r'^SHA-256 ([0-9a-f]{64})\s*$', prereg_text, re.M)
    if len(found) != 1:
        raise ValueError('docs/prereg.md must hold exactly one "SHA-256 <hash>" line')
    return found[0]


def parse(text):
    """Split list.txt into its header fields, rows, exclusion codes and
    classes."""
    lines = text.split('\n')
    head = dict(line.split(': ', 1) for line in lines[:6] if ': ' in line)
    rows, codes, classes = [], {}, {}
    section = None
    for line in lines:
        if line.startswith('Sealed list, in implementation order'):
            section = 'rows'
        elif line == 'Exclusion codes':
            section = 'codes'
        elif line.startswith('Classification of every catalogue entry'):
            section = 'classes'
        elif not line or line.startswith('n | '):
            continue
        elif section == 'rows':
            cells = [c.strip() for c in line.split(' | ')]
            if len(cells) != 6:
                raise ValueError('bad list row: %r' % line)
            rows.append(cells)
        elif section in ('codes', 'classes'):
            name, value = line.split(': ', 1)
            (codes if section == 'codes' else classes)[name] = value
    return head, rows, codes, classes


def check_text(text, want_hash, catalogue=None):
    """Raise ValueError unless the list matches its seal and its rule.
    Returns the sigrok ids in implementation order."""
    data = text.encode('utf-8')
    if data.startswith(b'\xef\xbb\xbf') or b'\r' in data:
        raise ValueError('list.txt must be LF only, with no byte-order mark')
    got = hashlib.sha256(data).hexdigest()
    if got != want_hash:
        raise ValueError('SHA-256 %s does not match the seal %s' % (got, want_hash))
    head, rows, codes, classes = parse(text)
    salt = head.get('Salt', '')
    if not re.fullmatch(r'[0-9a-f]{64}', salt):
        raise ValueError('no 32-byte salt in the header')
    keys = []
    for n, (num, ident, _proto, _lines, _roles, key) in enumerate(rows, 1):
        if num != str(n):
            raise ValueError('row %s out of sequence' % num)
        want = hashlib.sha256((salt + ident).encode('utf-8')).hexdigest()
        if key != want:
            raise ValueError('sort key of %s is not SHA-256(salt + id)' % ident)
        keys.append(key)
    if keys != sorted(keys):
        raise ValueError('rows are not in ascending key order')
    listed = [r[1] for r in rows]
    included = sorted(k for k, v in classes.items() if v == 'I')
    if sorted(listed) != included:
        raise ValueError('listed protocols differ from the entries classed I: %s'
                         % sorted(set(listed) ^ set(included)))
    bad = sorted(k for k, v in classes.items() if v != 'I' and v not in codes)
    if bad:
        raise ValueError('undefined exclusion codes for %s' % bad)
    if catalogue is not None and set(classes) != set(catalogue):
        raise ValueError('classes do not cover the catalogue: %s'
                         % sorted(set(classes) ^ set(catalogue)))
    return listed


def installed_catalogue():
    """The decoder ids of the installed pysigrok decoders, or None."""
    try:
        from importlib.metadata import entry_points
        import sigrokdecode  # noqa: F401
    except ImportError:
        return None
    return {ep.name for ep in entry_points(group='pysigrok.decoders')}


def check():
    with open(PREREG, encoding='utf-8') as f:
        want = sealed_hash(f.read())
    with open(os.path.join(OPENED, 'list.txt'), 'rb') as f:
        text = f.read().decode('utf-8')
    catalogue = installed_catalogue()
    order = check_text(text, want, catalogue)
    print('list.txt matches the seal %s' % want)
    print('order re-derived from the salt; %d protocols' % len(order))
    print('catalogue coverage: %s' % ('checked, %d decoders' % len(catalogue)
                                      if catalogue else 'skipped (no sigrokdecode)'))
    for n, ident in enumerate(order, 1):
        print('%2d %s' % (n, ident))


def tag_exists(tag):
    r = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', 'refs/tags/' + tag],
                       cwd=ROOT, capture_output=True)
    return r.returncode == 0


def open_list(sealed):
    if not tag_exists(TAG):
        raise SystemExit('tag %s does not exist; the list opens after it (docs/prereg.md)'
                         % TAG)
    os.makedirs(OPENED, exist_ok=True)
    for name in ('list.txt', 'make_list.py'):
        dest = os.path.join(OPENED, name)
        if os.path.exists(dest):
            raise SystemExit('%s exists; the list is already open' % dest)
        shutil.copyfile(os.path.join(sealed, name), dest)
    check()


def main(argv):
    if argv[:1] == ['check'] and len(argv) == 1:
        check()
    elif argv[:1] == ['open'] and len(argv) == 2:
        open_list(argv[1])
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except ValueError as e:
        raise SystemExit('prereg check failed: %s' % e)
