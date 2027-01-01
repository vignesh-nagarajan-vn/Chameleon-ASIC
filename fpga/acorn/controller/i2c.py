"""One transfer of Linux's I2C driver, in a process of its own, because it may hang there.

    python3 i2c.py /dev/i2c-N write 0x50 18 2a     register 0x18 gets 0x2a (all hex)
    python3 i2c.py /dev/i2c-N read 0x50 18 4       four bytes from register 0x18
    python3 i2c.py /dev/i2c-N timeout 1000         how long the driver waits, in units of 10 ms

It prints one line of JSON: how long the call took, the error, and what came."""

import ctypes
import errno
import fcntl
import json
import os
import sys
import time

I2C_TIMEOUT, I2C_RDWR, READ = 0x0702, 0x0707, 1         # linux/i2c-dev.h, linux/i2c.h


class Message(ctypes.Structure):
    _fields_ = [('addr', ctypes.c_uint16), ('flags', ctypes.c_uint16), ('len', ctypes.c_uint16), ('buf', ctypes.c_void_p)]


class All(ctypes.Structure):
    _fields_ = [('msgs', ctypes.POINTER(Message)), ('nmsgs', ctypes.c_uint32)]


def transfer(fd, address, out, count=0):
    """Write `out`, then read `count` bytes behind a repeated START. Returns what came."""
    first, second = ctypes.create_string_buffer(bytes(out), len(out)), ctypes.create_string_buffer(max(count, 1))
    both = (Message * 2)(Message(address, 0, len(out), ctypes.addressof(first)),
                         Message(address, READ, count, ctypes.addressof(second)))
    fcntl.ioctl(fd, I2C_RDWR, All(both, 2 if count else 1))
    return second.raw[:count]


def main(device, what, *words):
    fd = os.open(device, os.O_RDWR)
    began, error, got = time.monotonic(), None, b''
    try:
        if what == 'timeout':
            fcntl.ioctl(fd, I2C_TIMEOUT, int(words[0]))
        else:
            address, register, *rest = (int(w, 16) for w in words)
            got = transfer(fd, address, [register] + (rest if what == 'write' else []), rest[0] if what == 'read' else 0)
    except OSError as e:
        error = errno.errorcode.get(e.errno, str(e.errno))
    ended = time.monotonic()                    # one clock for all processes of this computer
    print(json.dumps(dict(seconds=round(ended - began, 4), ended=ended, error=error, got=got.hex())), flush=True)


if __name__ == '__main__':
    main(*sys.argv[1:])
