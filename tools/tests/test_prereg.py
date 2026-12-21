"""scripts/prereg.py, which opens and checks the sealed protocol list
(docs/prereg.md), on a list made here with the same format and rule."""

import hashlib
import importlib.util
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    'prereg', os.path.join(HERE, '..', '..', 'scripts', 'prereg.py'))
prereg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prereg)

SALT = '00' * 31 + '2a'
CLASSES = {'aaa': 'I', 'bbb': 'X-DONE', 'ccc': 'I', 'ddd': 'I', 'eee': 'X-PINS'}


def make_list(salt=SALT, classes=CLASSES, swap=False):
    key = lambda name: hashlib.sha256((salt + name).encode()).hexdigest()
    order = sorted((k for k, v in classes.items() if v == 'I'), key=key)
    if swap:
        order[0], order[1] = order[1], order[0]
    lines = ['Chameleon sealed list test', 'Method: test', 'Catalogue: test',
             'Salt: ' + salt, 'Order: test', '',
             'Sealed list, in implementation order (%d protocols)' % len(order),
             'n | sigrok id | protocol | lines | roles | sort key']
    lines += ['%d | %s | P | 1 | r | %s' % (n, k, key(k)) for n, k in enumerate(order, 1)]
    lines += ['', 'Exclusion codes', 'X-DONE: done', 'X-PINS: pins', '',
              'Classification of every catalogue entry (%d)' % len(classes)]
    lines += ['%s: %s' % kv for kv in sorted(classes.items())]
    return '\n'.join(lines) + '\n'


def seal(text):
    return hashlib.sha256(text.encode()).hexdigest()


def test_good_list_passes_and_gives_the_order():
    text = make_list()
    order = prereg.check_text(text, seal(text), catalogue=set(CLASSES))
    assert sorted(order) == ['aaa', 'ccc', 'ddd']


@pytest.mark.parametrize('bad', ['crlf', 'hash', 'order', 'class', 'catalogue'])
def test_tampering_fails(bad):
    text = make_list()
    want = seal(text)
    catalogue = set(CLASSES)
    if bad == 'crlf':
        text = text.replace('\n', '\r\n')
        want = seal(text)
    elif bad == 'hash':
        text = text.replace('Method: test', 'Method: tset')
    elif bad == 'order':
        text = make_list(swap=True)
        want = seal(text)
    elif bad == 'class':
        text = make_list(classes={**CLASSES, 'bbb': 'X-NEW'})
        want = seal(text)
    elif bad == 'catalogue':
        catalogue = catalogue | {'fff'}
    with pytest.raises(ValueError):
        prereg.check_text(text, want, catalogue)


def test_seal_in_prereg_md():
    with open(prereg.PREREG, encoding='utf-8') as f:
        assert prereg.sealed_hash(f.read()).startswith('844c2ce9')
