#!/usr/bin/env python3
"""The programs of a Raspberry Pi that the kit asks, for the test in simulation. The name that it is
called by says which one it is. State is in the files of CHAMELEON_TREE. What they print has the form of
the real ones, written by hand from their sources and manuals."""

import json
import os
import shutil
import socket
import sys

TREE = os.environ['CHAMELEON_TREE']
ME, WORDS = os.path.basename(sys.argv[0]), sys.argv[1:]
RP1 = TREE + '/sys/devices/platform/axi/1000120000.pcie/'


def there(path):
    return os.path.lexists(TREE + path)


def text(path, default=''):
    try:
        with open(TREE + path) as f:
            return f.read()
    except OSError:
        return default


def put(path, content):
    os.makedirs(os.path.dirname(TREE + path), exist_ok=True)
    with open(TREE + path, 'w') as f:
        f.write(content)


def levels():
    try:
        s = socket.socket(socket.AF_UNIX)
        s.connect(TREE + '/controller')
        s.sendall(b'l\n')
        return int(s.recv(10))
    except OSError:
        return 3


def bus(on):
    device = RP1 + '1f0007c000.i2c'
    if on:
        os.makedirs(device + '/i2c-3')
        os.symlink(TREE + '/sys/bus/platform/drivers/i2c_designware', device + '/driver')
        os.symlink(device + '/i2c-3', TREE + '/sys/bus/i2c/devices/i2c-3')
        put('/dev/i2c-3', '')
    elif os.path.exists(device):
        shutil.rmtree(device)
        os.remove(TREE + '/sys/bus/i2c/devices/i2c-3')
        os.remove(TREE + '/dev/i2c-3')


def dtoverlay():
    loaded = json.loads(text('/loaded', '["vc4-kms-v3d-pi5"]'))
    if WORDS == ['-l']:
        print('Overlays (in load order):')
        for n, name in enumerate(loaded):
            print('%d:  %s' % (n, name))
        return
    if WORDS[0] == '-r':
        loaded.remove(WORDS[1])
        bus(False)
    else:
        assert WORDS[0] == '-d' and WORDS[2:] == ['chameleon-i2c3'] and os.path.exists(WORDS[1] + '/chameleon-i2c3.dtbo'), WORDS
        loaded.append(WORDS[2])
        if 'NOBUS' in os.environ:
            with open(TREE + '/dmesg', 'a') as f:
                f.write('i2c_designware 1f0007c000.i2c: probe failed\n')
        else:
            bus(True)
    put('/loaded', json.dumps(loaded))


def pinctrl():
    mux = json.loads(text('/mux', '{"14": "a4", "15": "a4"}'))
    if WORDS[0] == 'set':
        mux.update({pin: WORDS[2] for pin in WORDS[1].split(',')} if 'NOPINS' not in os.environ else {})
        put('/mux', json.dumps(mux))
        return
    if WORDS == ['get', '6,7']:
        for pin in '67':
            print(' %s: %s    pu | -- // GPIO%s = none' % (pin, mux.get(pin, 'no'), pin))
        return
    assert WORDS == ['get', '14,15'], WORDS
    names = {'a3': ('a3', 'pu', 'SDA3', 'SCL3'), 'a4': ('a4', 'pn', 'TXD0', 'RXD0')}[mux['14']]
    for k in 0, 1:
        print('%d: %s    %s | %s // GPIO%d = %s' % (14 + k, names[0], names[1], 'hi' if levels() >> k & 1 else 'lo', 14 + k, names[2 + k]))


def systemctl():
    what, unit = WORDS
    if what == 'is-active':
        print(text('/getty') or 'inactive')
    else:
        put('/getty', {'start': 'active', 'stop': 'inactive'}[what])
        with open(TREE + '/systemctl', 'a') as f:
            f.write('%s %s\n' % (what, unit))


def sudo():
    while '=' in WORDS[0]:
        name, value = WORDS.pop(0).split('=', 1)
        os.environ[name] = value
    os.execvp(WORDS[0], WORDS)


def bash():
    """run.sh calls ../pi/load.sh, which needs a card. With LOADED=1 that is skipped: the model is there."""
    if not (WORDS and WORDS[0].endswith('/load.sh') and 'LOADED' in os.environ):
        os.execv('/bin/bash', ['bash'] + WORDS)


{'dtoverlay': dtoverlay, 'sudo': sudo, 'bash': bash, 'pinctrl': pinctrl, 'systemctl': systemctl, 'modprobe': lambda: None,
 'dmesg': lambda: print(text('/dmesg'), end=''), 'who': lambda: print(text('/who'), end=''), 'ps': lambda: print(text('/ps'), end='')}[ME]()
