"""The chip on an Arty, as a program on the Raspberry Pi next to it sees it.

`artyhost` (host.c) moves the JTAG pins. This file talks to it in lines of text. The frames,
addresses and the assembler are the repository's own (tools/chameleon)."""

import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..', '..')
FIRMWARE = os.path.join(HERE, '..', 'firmware')
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon import asm, host  # noqa: E402

STA, ANSWER, SEND = 0, 1, 2      # engines
PHY = 1                          # the address of the PHY on MDIO
UIO_DV, UIO_TX_CLK, UIO_MDIO = 0, 1, 2
MAC, IP = '02:00:00:43:48:4d', '192.168.0.2'
BMCR, BMSR, ID1, ID2, ANAR, ANLPAR, PHYSTS, PHYCR = 0, 1, 2, 3, 4, 5, 0x10, 0x19


class Arty:
    def __init__(self, program=os.environ.get('ARTYHOST', os.path.join(HERE, '..', 'build', 'artyhost'))):
        self.p = subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        magic, status = self.ask('id').split()
        if magic != '43484132':
            raise RuntimeError('no Arty build of the chip here: %s' % magic)
        self.mhz = 1200 / (int(status, 16) >> 16 & 255)
        self.next = 0
        self.ask('ctrl 1')
        self.ask('ctrl 0')
        assert self.read(host.global_addr(host.G_ID)) == [host.ID]
        for k in range(5):      # after a reset they show the pins of engine 0
            self.write(host.xbar_out_addr(k), [host.route(host.SRC_CONST0)])

    def ask(self, line):
        self.p.stdin.write(line + '\n')
        self.p.stdin.flush()
        answer = self.p.stdout.readline()
        if not answer:
            raise RuntimeError('artyhost stopped')
        return answer.strip()

    def close(self):
        self.p.stdin.close()
        self.p.wait()

    def register(self, n):
        return int(self.ask('g %x' % n), 16)

    def write(self, address, words):
        words = list(words)
        for at in range(0, len(words), 256):
            self.ask('w %x ' % (address + at) + ' '.join('%x' % w for w in words[at:at + 256]))

    def read(self, address, count=1):
        return [int(w, 16) for w in self.ask('r %x %x' % (address, count)).split()]

    def load(self, engine, path, change=None, div=1, **cfg):
        """Put a program behind the programs that are there, and check it. `change` gives other
        words for labels."""
        prog = asm.assemble_file(path, self.next)[0]
        words = [w & 0xFFFFFFFF for w in prog.words]
        for name, value in (change or {}).items():
            words[prog.labels[name] - prog.base] = value
        self.next += len(words)
        self.write(prog.base, words)
        assert self.read(prog.base, len(words)) == words
        self.write(host.engine_addr(engine, host.CFG0), host.cfg_words(prog.config(), round(div * 256), **cfg))
        return prog

    def start(self, *engines):
        for e in engines:
            self.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])

    def level(self, engine):
        status = self.read(host.engine_addr(engine, host.FIFO_STATUS))[0]
        return status & 3, status >> 2 & 3

    # MDIO, by programs/mdio/mdio_sta.cham as it is.

    def station(self):
        """The station on engine 0: MDC is uo[5], MDIO is uio[2]."""
        prog = self.load(STA, os.path.join(ROOT, 'programs', 'mdio', 'mdio_sta.cham'),
                         out_right=False, in_right=False, out_base=1, in_base=1)
        self.write(host.xbar_out_addr(5), [host.route(host.src_engine(STA, 0))])
        pin = host.src_engine(STA, 1)
        self.write(host.xbar_bidir_addr(UIO_MDIO), [host.route(pin, pin)])
        self.write(host.xbar_in_addr(STA), [host.input_selects([None, host.in_pin_uio(UIO_MDIO)])])
        self.start(STA)
        return prog

    def mdio_write(self, reg, value, phy=PHY):
        self.write(host.engine_addr(STA, host.TX_FIFO), [0x5 << 28 | phy << 23 | reg << 18 | 2 << 16 | value])

    def mdio_read(self, reg, phy=PHY):
        """The value, or None if nobody answered."""
        self.write(host.engine_addr(STA, host.TX_FIFO), [0x6 << 28 | phy << 23 | reg << 18])
        for _ in range(100):
            if self.level(STA)[1]:
                word = self.read(host.engine_addr(STA, host.RX_FIFO))[0]
                return None if word >> 16 & 1 else word & 0xFFFF
        raise TimeoutError('no word from the station')

    # Ping.

    def pinger(self, change=None):
        """mii_answer and mii_send. `change` as in load, for mii_answer."""
        start = self.next
        for e in (ANSWER, SEND):
            self.write(host.engine_addr(e, host.CONTROL), [host.CTRL_STOP])
        self.write(host.global_addr(host.G_FLAGS_CLR), [1])
        answer = self.load(ANSWER, os.path.join(FIRMWARE, 'mii_answer.cham'), change)
        send = self.load(SEND, os.path.join(FIRMWARE, 'mii_send.cham'))
        self.pinger_words = self.next - start
        assert self.next <= 0x27F
        for reg, value in [(host.L_DIV, 0x400), (host.L_CTRL, host.lane_ctrl(32)), (host.L_SYNC, host.lane_sync(2, 2))] + \
                host.lane_crc_preset('a', 32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF):
            self.write(host.lane_addr(0, reg), [value])
        rxd = [host.in_pin_ui(k) for k in (1, 2, 3, 4)]
        dv = host.in_pin_uio(UIO_DV)
        # The filter on TX_CLK is there for its delay: TXD then moves 65 to 150 ns after TX_CLK rises (mii_send.cham).
        delay = 8 if self.mhz >= 58 else 4
        ui, uio = host.filter_words({**{pin: 8 for pin in rxd + [dv]}, host.in_pin_uio(UIO_TX_CLK): delay})
        self.write(host.X_FILTER_UI, [ui, uio])
        self.write(host.xbar_in_addr(ANSWER), [host.input_selects(rxd + [host.in_pin_ui(0), dv])])
        self.write(host.xbar_in_addr(SEND), [host.input_selects([host.in_pin_uio(UIO_TX_CLK)])])
        for k in range(5):
            self.write(host.xbar_out_addr(k), [host.route(host.src_engine(SEND, k))])
        self.start(ANSWER, SEND)
        self.labels = {**answer.labels, **send.labels}
        return answer

    def counters(self):
        """Of the chip, then of the watcher."""
        chip = {n: self.read(self.labels[n])[0] for n in ('answers', 'bad_fcs', 'dropped')}
        return chip | {'frames in': self.register(0x20), 'frames out': self.register(0x21), 'RX_ER': self.register(0x22)}

    def clocks(self):
        """RX_CLK and TX_CLK in MHz, against the clock of the chip."""
        a = [self.register(n) for n in (0x1b, 0x23, 0x24)]
        time.sleep(0.05)
        b = [self.register(n) for n in (0x1b, 0x23, 0x24)]
        t, rx, tx = ((y - x) & 0xFFFFFFFF for x, y in zip(a, b))
        return rx * self.mhz / t, tx * self.mhz / t
