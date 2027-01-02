"""Which line of a Python script sends which byte? Asked without a wire, a chip or a debugger.

    python3 pytruth.py SCRIPT.py        one line of JSON for each data byte

The script and smbus2 are the real ones. Only `fcntl.ioctl` is replaced, before smbus2 is loaded: it plays the
two devices, and at each transfer it asks Python for the lines of the script that are at work
(`sys._getframe`). The same script runs later on the real bus."""

import ctypes
import fcntl
import json
import os
import runpy
import sys

import spell

SCRIPT = os.path.abspath(sys.argv[1])
MEMORY, REGISTERS = b'\xff' * 256, [[21, 0], [0, 0], [75, 0], [80, 0]]
I2C_SLAVE, I2C_FUNCS, I2C_RDWR, I2C_SMBUS = 0x0703, 0x0705, 0x0707, 0x0720
devices, at = spell.Devices(MEMORY, REGISTERS), [0]


def lines():
    """[function, line] of the script, the outermost first."""
    frame, found = sys._getframe(2), []
    while frame:
        if os.path.abspath(frame.f_code.co_filename) == SCRIPT:
            found.insert(0, [frame.f_code.co_qualname, frame.f_lineno])
        frame = frame.f_back
    return found


def ioctl(fd, request, argument=0, mutate=True):
    if request == I2C_SLAVE:
        at[0] = argument
    elif request == I2C_FUNCS:
        argument.value = 0x0FFF0009
    elif request in (I2C_RDWR, I2C_SMBUS):
        if request == I2C_RDWR:
            every = [argument.msgs[k] for k in range(argument.nmsgs)]
            sent = [(m.addr, True, m.len) if m.flags & 1 else (m.addr, False, ctypes.string_at(m.buf, m.len)) for m in every]
        else:
            s, union = argument, argument.data
            size = s.size
            count = union.contents.block[0] if size in spell.BLOCKS else 2
            data = bytes(union.contents.block[1:1 + count]) if size in spell.BLOCKS else ctypes.string_at(union, 2) if union else b''
            sent = spell.messages(at[0], bool(s.read_write), s.command, size, data)
        answers, rows = devices.call(sent)
        for kind, address, value in rows:
            print(json.dumps(dict(kind=kind, address=address, value=value, stack=lines())), file=OUT)
        if request == I2C_RDWR:
            for m, got in zip([m for m in every if m.flags & 1], answers):
                ctypes.memmove(m.buf, got, len(got))
        elif answers:
            if size in spell.BLOCKS:
                for k, v in enumerate(answers[0]):
                    union.contents.block[1 + k] = v
            else:
                ctypes.memmove(union, answers[0], len(answers[0]))
    else:
        raise OSError(25, 'not in pytruth.py: %x' % request)
    return 0


OUT, real = sys.stdout, os.open
sys.stdout = open(os.devnull, 'w')
fcntl.ioctl = ioctl
os.open = lambda path, *more: real('/dev/null' if str(path).startswith('/dev/i2c-') else path, *more)
sys.argv = [SCRIPT]
runpy.run_path(SCRIPT, run_name='__main__')
OUT.flush()
