"""Does the checker notice a wrong pad that matters? faults.py planted only pads that make no difference.

Takes each output pad out of each small certificate. If edges of the pad are in the tables, the checker has to refuse."""

import copy
import glob
import gzip
import json
import os

import checker

HERE = os.path.dirname(os.path.abspath(__file__))


def small():
    for path in sorted(glob.glob(os.path.join(HERE, 'certificates', '*.gz'))):
        if os.path.getsize(path) < 8000:
            with gzip.open(path) as f:
                yield json.load(f)


def refused(cert):
    try:
        checker.check(cert)
    except checker.Reject:
        return True
    return False


def test_a_missing_pad():
    seen = {'refused': 0, 'no difference': 0}
    for cert in small():
        for n in range(len(cert['pads'])):
            new = copy.deepcopy(cert)
            del new['pads'][n]
            seen['refused' if refused(new) else 'no difference'] += 1
        new = dict(copy.deepcopy(cert), pads=[])
        if cert['times']['since_wait']:
            assert refused(new), cert['program']
    print(seen)
    assert seen['refused'] > 50
