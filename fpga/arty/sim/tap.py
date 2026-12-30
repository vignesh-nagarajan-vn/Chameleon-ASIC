"""The real `ping` of Linux against the simulated board, with the script of the real one (pi/ping.py). A TAP
device takes the place of the USB adapter, and this file is the cable. Needs root, ping, ip and tcpdump.

    fpga/arty/build.sh sim && sudo python3 fpga/arty/sim/tap.py"""

import fcntl
import os
import select
import struct
import sys
import threading
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pi'))
import ping  # noqa: E402
from adapter import Adapter, sh  # noqa: E402
from arty import BMSR, Arty  # noqa: E402

SIM = os.environ.get('ARTYHOST', os.path.expanduser('~/.cache/chameleon/arty/sim'))


class Cable(Arty):
    """The board, and a thread that carries frames between it and the TAP device."""
    def __init__(self, tap):
        self.tap, self.lock, self.stop = tap, threading.RLock(), False
        super().__init__(SIM)
        self.thread = threading.Thread(target=self.carry, daemon=True)

    def ask(self, line):
        with self.lock:
            return super().ask(line)

    def carry(self):
        while not self.stop:
            if select.select([self.tap], [], [], 0)[0]:
                data = os.read(self.tap, 2000).ljust(60, b'\0')
                self.ask('frame f 18 ' + (data + zlib.crc32(data).to_bytes(4, 'little')).hex())
            self.ask('run 64')
            for text in self.ask('got').split(';')[:-1]:
                data = bytes.fromhex(text.split()[2])
                if zlib.crc32(data[:-4]).to_bytes(4, 'little') == data[-4:]:     # the adapter's part
                    os.write(self.tap, data[:-4])
            time.sleep(0)


def main():
    tap = os.open('/dev/net/tun', os.O_RDWR)
    fcntl.ioctl(tap, 0x400454CA, struct.pack('16sH', b'arty0', 0x1002))      # TUNSETIFF: TAP, no header
    adapter = Adapter('arty0', check=False)
    board = Cable(tap)
    try:
        def idle(us):
            board.ask('run %x' % us)
        ping.fresh_phy(board, idle)
        board.station()
        idle(300)
        board.mdio_write(ping.ANAR, ping.FD10)
        board.mdio_write(ping.BMCR, 0x1200)
        idle(300)
        assert board.mdio_read(BMSR) & 0x24 == 0x24
        board.thread.start()
        ok = ping.exam(board, adapter, None, 'sim', 10, 100, wait=5)
        print(board.ask('state'))
        return 0 if ok and board.ask('state').endswith('bad_times 0') else 1
    finally:
        board.stop = True
        board.thread.join() if board.thread.is_alive() else None
        board.close()
        adapter.close()
        sh('ip', 'link', 'del', 'arty0', check=False)


if __name__ == '__main__':
    sys.exit(main())
