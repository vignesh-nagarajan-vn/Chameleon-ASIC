"""The bench of demos/usb-break: a USB keyboard, the simulated chip in its
cable, a Linux guest on the other end, and a GDB on the chip.

    keyboard --cable--> chip --cable--> USB host --usbredir--> QEMU guest
                         ^ host SPI
    GDB --- remote protocol ---'

    KEYBOARD=PATH python3 bench.py HARNESS WAVEFILE USB_PORT GDB_PORT GUEST_LOG TEXT

The keyboard is QEMU's (qemukbd.py), on the sockets PATH.qtest and PATH.qmp.

What GDB sees:

    0x10000000 + 8n + k   byte k of the n-th report of the keyboard. The
                          program counter is the address of the report that
                          waits in the chip, and that one can be changed.
    0x04 to 0xff          a watchpoint on a key code of the HID usage tables
                          stops a report with that key in the first of its six
                          places. A key pressed while another one is still down
                          comes in a later place and passes
"""

import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path[:0] = [os.path.join(ROOT, 'demos', 'breakpoints'), os.path.join(ROOT, 'demos', 'usb')]

from board import log                        # noqa: E402
from cable import Cable                      # noqa: E402
from chameleon import asm, usbbreak          # noqa: E402
from gdbstub import Stub                     # noqa: E402
from history import Stream                   # noqa: E402
from qemukbd import QemuKeyboard             # noqa: E402
from usbsim import hostctl, usbredir         # noqa: E402

REPORTS = 0x10000000
KEY = 2                                      # the first key code of a report
STEP_SLOT = usbbreak.SLOTS - 1


class Report:
    write = False                            # it changes nothing that GDB can see

    def __init__(self, address, key, clock, original=None):
        self.address, self.key, self.clock = address, key, clock
        self.value, self.original = key, original
        self.shown = False

    def __str__(self):
        return 'the key in the report at 0x%x' % self.address

    def matches(self, address, _):
        return self.key == address


class Bus:
    """The chip as its host sees it. SPI goes through the simulated pins, so
    every access costs bus time, as it would on a board."""

    def __init__(self, cable):
        self.cable = cable
        self.pending, self.watches, self.changed, self.polls = None, {}, {}, 0
        self.passed = 0                      # reports the chip has let go
        self.history = Stream(self)
        self.stub = Stub(self, log)
        programs = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_break', 'usb_break.cham'))
        self.down = next(p for p in programs if p.name == 'usb_break_down')
        for address, words in usbbreak.setup(programs):
            cable.poke(address, words)
        cable.longest_quiet()                # nobody drives the cable during the load
        log('%d words loaded, the chip is in the cable' % sum(len(p.words) for p in programs))

    def arm(self, slot, words=None):
        for address, part in usbbreak.writes(*(words or usbbreak.empty(self.down, slot))):
            self.cable.poke(address, part)

    # What the stub needs
    def step(self, on):
        self.arm(STEP_SLOT, usbbreak.every_report(self.down, STEP_SLOT) if on else None)

    def set_watches(self, wanted):
        wanted = {address for address, _ in wanted}
        if len(wanted) > STEP_SLOT or any(not 4 <= address <= 0xFF for address in wanted):
            return False
        for key in [k for k in self.watches if k not in wanted]:
            self.arm(self.watches.pop(key))
        for key in wanted - set(self.watches):
            slot = min(set(range(STEP_SLOT)) - set(self.watches.values()))
            self.arm(slot, usbbreak.breakpoint(self.down, slot, KEY, key))
            self.watches[key] = slot
        return True

    def report(self, n):
        sent = self.cable.device.sent
        return self.changed.get(n, sent[n] if n < len(sent) else None)

    def look(self, address):
        if address <= 0xFF:
            return address
        n, k = divmod(address - REPORTS, 8)
        report = self.report(n) if n >= 0 else None
        return report[k] if report else None

    def change(self, address, data):
        if not self.pending or not data or address < self.pending.address \
                or address + len(data) > self.pending.address + 8:
            return False                     # it has passed, or it is not here yet
        n, k = divmod(address - REPORTS, 8)
        report = bytearray(self.report(n))
        report[k:k + len(data)] = data
        self.changed[n] = bytes(report)
        self.cable.poke(usbbreak.BYTES + k, list(data))
        return True

    def release(self):
        p, self.pending = self.pending, None
        if not p:
            return
        self.passed += 1
        for address, words in usbbreak.release():
            self.cable.poke(address, words)
        if p.shown:
            log('report %d: held for %.1f ms of bus time, %d polls answered NAK' % (
                (p.address - REPORTS) // 8, (self.cable.clock - p.clock) / 60e3, self.polls))

    def past_events(self):
        return self.passed

    def past_event(self, n):
        return Report(REPORTS + 8 * n, self.report(n)[KEY], None,
                      self.cable.device.sent[n][KEY])

    def monitor(self, command):
        return 'nothing to show\n'

    def polled(self):
        """After each poll of the computer: has the chip stopped a report?"""
        if self.pending:
            self.polls += 1
        elif self.cable.stopped():
            data = self.cable.peek(usbbreak.BYTES, 8)
            self.polls = 0                   # the ones that the stop costs
            self.passed = len(self.cable.device.sent) - 1
            self.pending = Report(REPORTS + 8 * (len(self.cable.device.sent) - 1),
                                  data[KEY], self.cable.clock)
            self.stub.frozen()
        else:
            self.passed = len(self.cable.device.sent)


async def main(harness, wave, usb_port, gdb_port, guest_log, text):
    keyboard = QemuKeyboard.from_environment()
    cable = Cable(keyboard, harness, wave)
    bus = Bus(cable)
    typed = done = False
    over = asyncio.Event()

    async def on_poll(data):
        nonlocal typed, done
        bus.polled()
        if not typed:
            with open(guest_log, 'rb') as f:
                if b'the shell waits' in f.read():
                    keyboard.type_text(text + '\n')
                    typed = True
                    log('the keyboard types %s and Enter, at clock %d' % (text, cable.clock))
        elif not keyboard.keys and not keyboard.unacknowledged and not done:
            done = True
            log('the keyboard has sent its last report')

    async def computer(reader, writer):
        log('QEMU connected')
        host = hostctl.Host(cable, nak_limit=300)
        bridge = usbredir.Bridge(host, reader, writer, log=log, on_poll=on_poll)
        try:
            await bridge.run()
        finally:
            over.set()

    await asyncio.start_server(computer, '127.0.0.1', int(usb_port))
    await asyncio.start_server(bus.stub.serve, '127.0.0.1', int(gdb_port))
    log('ready: USB on port %s, GDB on port %s' % (usb_port, gdb_port))
    await over.wait()
    log('longest quiet time on the keyboard\'s cable: %.2f ms' % cable.longest_quiet())
    cable.close()


if __name__ == '__main__':
    asyncio.run(main(*sys.argv[1:]))
