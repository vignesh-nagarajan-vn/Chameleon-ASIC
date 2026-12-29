"""Does the serial port of the Raspberry Pi lose bytes by itself? 8,192 random bytes at 230,400 baud
through the loopback inside its PL011, again and again. The chip and the wires have no part in it.

    sudo python3 loopback.py [SECONDS]"""

import fcntl
import json
import os
import select
import struct
import sys
import termios
import time

from drivers import open_port

BAUD, SIZE, LOOP, TIOCGICOUNT = 230400, 8192, 0x8000, 0x545D


def counters(fd):
    """Of the kernel: received, sent, framing errors, overruns, parity errors, breaks, buffer overruns."""
    return struct.unpack('20i', fcntl.ioctl(fd, TIOCGICOUNT, bytes(80)))[4:11]


def once(data):
    fd = open_port(BAUD)
    try:
        fcntl.ioctl(fd, termios.TIOCMBIS, struct.pack('i', LOOP))
        time.sleep(0.01)
        termios.tcflush(fd, termios.TCIOFLUSH)
        before, got, sent, end = counters(fd), b'', 0, time.time() + len(data) * 10 / BAUD + 1
        while len(got) < len(data) and time.time() < end:
            can_read, can_write, _ = select.select([fd], [fd] if sent < len(data) else [], [], 0.2)
            if can_write:
                sent += os.write(fd, data[sent:sent + 256])
            if can_read:
                got += os.read(fd, 4096)
        after = counters(fd)
        fcntl.ioctl(fd, termios.TIOCMBIC, struct.pack('i', LOOP))
    finally:
        os.close(fd)
    return got, [b - a for a, b in zip(before, after)]


def main(seconds=60):
    end, runs, bad = time.time() + float(seconds), 0, 0
    while time.time() < end:
        data = os.urandom(SIZE)
        got, counts = once(data)
        runs += 1
        if got != data:
            bad += 1
            first = next((k for k, (x, y) in enumerate(zip(got, data)) if x != y), len(got))
            missing = len(data) - len(got)
            print(json.dumps(dict(first=first, missing=missing, one_gap=got[first:] == data[first + missing:],
                                  counts=counts)), flush=True)
    print('loopback runs', runs, 'bad', bad)


if __name__ == '__main__':
    main(*sys.argv[1:])
