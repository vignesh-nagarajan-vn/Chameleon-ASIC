"""The computer's end of the simulated chip, for usbsim.hostctl.Host, with any
packet-level device model on the other cable."""

import subprocess

from chameleon import host
from usbsim import link


def symbols(packet):
    return ''.join(str(dp * 2 + dm) for dp, dm in link.encode(packet))


class Cable:
    def __init__(self, device, *command):
        """`device` has receive(packet) -> packet or None, and reset().
        `command` runs harness.cpp."""
        self.device = device
        self.trace = []         # (clock, 'computer', 'chip' or 'device', text)
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True)
        self.clock = 0
        self.last_error = None

    def close(self):
        self.process.stdin.close()
        self.process.wait()
        self.process.stdout.close()

    def _device(self, raw):
        packet, error = link.decode([(int(c) >> 1, int(c) & 1) for c in raw + '0'])
        assert not error, 'the device got a bad packet: %s' % error
        self.trace.append((self.clock, 'chip', link.describe(packet)))
        reply = self.device.receive(packet)
        if reply is None:
            return '-'
        self.trace.append((self.clock, 'device', link.describe(reply)))
        return symbols(reply)

    def call(self, op, arg):
        print(op, arg, file=self.process.stdin, flush=True)
        while True:
            line = self.process.stdout.readline()
            if not line:
                raise RuntimeError('the simulator stopped')
            kind, _, rest = line.strip().partition(' ')
            if kind == 'd':
                print(self._device(rest), file=self.process.stdin, flush=True)
            elif kind == 'z':
                self.trace.append((self.clock, 'chip', 'bus reset'))
                self.device.reset()
            else:
                clocks, _, data = rest.partition(' ')
                self.clock = int(clocks)
                return data

    def idle(self, clocks):
        self.call('i', clocks)

    def stopped(self):
        return self.call('q', 0) == '1'

    def longest_quiet(self):
        """Longest time without the chip on the device's cable, in ms."""
        return int(self.call('k', 0)) / 60000

    def _spi(self, frame):
        return bytes.fromhex(self.call('s', bytes(frame).hex()))

    def poke(self, addr, words):
        self._spi(host.write_frame(addr, words))

    def peek(self, addr, count=1):
        return host.parse_read(self._spi(host.read_frame(addr, count)), count)

    # What usbsim.hostctl.Host needs.

    async def send(self, packet):
        self.trace.append((self.clock, 'computer', link.describe(packet)))
        self.call('t', symbols(packet))

    async def receive(self, timeout_bits=18):
        raw = self.call('r', timeout_bits * 40)
        packet, self.last_error = (link.decode([(int(c) >> 1, int(c) & 1) for c in raw])
                                   if raw else (None, 'timeout'))
        self.trace.append((self.clock, 'chip up', self.last_error or link.describe(packet)))
        return None if self.last_error else packet

    async def reset(self):
        self.idle(400)
        self.trace.append((self.clock, 'computer', 'bus reset'))
        self.call('z', 10)
