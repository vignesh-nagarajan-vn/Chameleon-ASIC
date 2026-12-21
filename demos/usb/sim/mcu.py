"""The host processor of the USB device demo: an MCU on the chip's SPI.

The chip runs demos/usb/firmware/usb_dev.cham: it meets every bus deadline
on its own (tokens, ACK, NAK, sending a staged reply). The MCU does the
slow part with no deadline: it reads each record engine 0 pushes, passes
it to the device logic (usbsim.device.Keyboard, the same model the
packet-level tests use), and stages the device's next reply for each IN
endpoint in engine 1 (ep0) or engine 2 (ep1).
"""

import os

import cocotb
from cocotb.triggers import ClockCycles

from chameleon import asm, host
from usbsim import link

from pins import BIT

FIRMWARE = os.path.join(os.path.dirname(__file__), '..', 'firmware', 'usb_dev.cham')

F_EP0, F_EP1, F_RESET, F_SETUP = 1 << 0, 1 << 1, 1 << 6, 1 << 7
READY = {0: F_EP0, 1: F_EP1}
REPLIER = {0: 1, 1: 2}          # endpoint -> engine


def lane_regs():
    """Lane 0 sends, lane 1 receives: the registers of usb_ls_tx/rx."""
    tx = [(host.L_DIV, BIT * 256), (host.L_CRC_POLY, 0x8005_0000),
          (host.L_CRC_INIT, 0xFFFF_0000), (host.L_CRC_XOROUT, 0xFFFF_0000),
          (host.L_CTRL, 0x610)]
    rx = [(host.L_DIV, BIT * 256), (host.L_CRC_POLY, 0x8005_0000),
          (host.L_CRC_INIT, 0xFFFF_0000), (host.L_CTRL, 0x610),
          (host.L_SYNC, host.lane_sync(0x01, 8)), (host.L_CRC_RESIDUE, 0x800D_0000)]
    return ([(host.lane_addr(0, r), v) for r, v in tx]
            + [(host.lane_addr(1, r), v) for r, v in rx])


def stage_words(packet):
    """usb_dev_ep words for one reply packet."""
    pid = packet[0]
    if len(packet) == 1:
        return [0x80 | pid << 8 | 1 << 24]          # handshake
    data = list(link.payload(packet))
    words = [0x80 | pid << 8 | len(data) << 16]
    padded = data + [0] * (-len(data) % 4)
    return words + [int.from_bytes(bytes(padded[k:k + 4]), 'little')
                    for k in range(0, len(padded), 4)]


def record_bytes(words, count):
    """The bytes of a SETUP or OUT record (IN_RIGHT = 0: first byte highest,
    a partial last word in the low bits)."""
    data = b''.join(w.to_bytes(4, 'big') for w in words)
    full, rest = divmod(count, 4)
    return list(data[:4 * full] + (words[full].to_bytes(4, 'big')[-rest:] if rest else b''))


class Mcu:
    def __init__(self, dut, spi, keyboard):
        self.dut, self.spi, self.kb = dut, spi, keyboard
        self.staged = {0: None, 1: None}   # endpoint -> (packet, last_in, ep0_sent)
        self.pending = []
        self.events = []                   # what happened, for the test log
        self.resets = 0
        self.running = True

    async def load(self, pair_pins=(0, 1)):
        spi = self.spi
        progs = asm.assemble_file(FIRMWARE)
        for p in progs:
            await spi.write(p.base, p.words)
        for addr, value in lane_regs():
            await spi.write(addr, [value])
        dm, dp = pair_pins
        await spi.write(host.X_LANE_IN, [host.lane_input_selects(
            lane1_p=host.in_pin_uio(dm), lane1_n=host.in_pin_uio(dp))])
        oe = host.src_lane(0)
        await spi.write(host.xbar_bidir_addr(dm), [host.route(host.src_lane(0), oe_src=oe),
                                                   host.route(host.src_lane(0, n=True), oe_src=oe)])
        by_name = {p.name: p for p in progs}
        cfg = {
            0: host.cfg_words(by_name['usb_dev'].config(), 0x100, in_right=False,
                              autopush=True, push_bits=32),
            1: host.cfg_words(by_name['usb_dev_ep0'].config(), 0x100, autopull=True),
            2: host.cfg_words(by_name['usb_dev_ep1'].config(), 0x100, autopull=True),
            3: host.cfg_words(by_name['usb_dev_reset'].config(), 0x100),
        }
        self.cfg = cfg
        for engine in (3, 2, 1, 0):
            await spi.write(host.engine_addr(engine, host.CFG0), cfg[engine])
            await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])

    async def _flush(self, ep):
        """Drop a staged reply: restart its engine with an empty TX FIFO."""
        engine = REPLIER[ep]
        await self.spi.write(host.global_addr(host.G_FLAGS_CLR), [READY[ep]])
        await self.spi.write(host.engine_addr(engine, host.CONTROL),
                             [host.CTRL_START | host.CTRL_FIFO_CLEAR])
        self.staged[ep] = None

    async def _stage(self, ep):
        if self.staged[ep] is not None:
            return
        if ep == 1 and not self.kb.configuration:
            return                          # the chip NAKs until configured
        kb = self.kb
        reply = kb.receive(link.token(link.IN, kb.address, ep))
        if reply is None or reply[0] == link.NAK:
            return
        self.staged[ep] = (reply, kb.last_in, kb.ep0_sent)
        await self.spi.write(host.engine_addr(REPLIER[ep], host.TX_FIFO), stage_words(reply))
        await self.spi.write(host.global_addr(host.G_FLAGS_SET), [READY[ep]])

    async def _restage(self, ep):
        packet = self.staged[ep][0]
        await self.spi.write(host.engine_addr(REPLIER[ep], host.TX_FIFO), stage_words(packet))
        await self.spi.write(host.global_addr(host.G_FLAGS_SET), [READY[ep]])

    async def _record(self, status, words):
        kb = self.kb
        token = status >> 8 & 0xFF
        if token == link.IN:
            ep, answer = status & 0xFF, status >> 16 & 0xFF
            if self.staged.get(ep) is None:
                return
            packet, last_in, ep0_sent = self.staged[ep]
            if answer == link.ACK:
                self.events.append(('in', ep, link.describe(packet)))
                kb.last_in, kb.ep0_sent = last_in, ep0_sent
                kb.receive(link.handshake(link.ACK))
                self.staged[ep] = None
            elif packet[0] in link.DATA:
                self.events.append(('lost', ep))
                await self._restage(ep)          # the host asks again
            else:
                await self._restage(ep)          # STALL: until the next SETUP
            return
        count, acked = status & 0xFF, status >> 23 & 1
        packet = record_bytes(words, count)
        if token == link.SETUP:
            await self._flush(0)
        if acked:
            self.events.append((link.PID_NAMES[token], link.describe(packet)))
            kb.receive(link.token(token, kb.address, 0))
            kb.receive(packet)
        else:
            self.events.append(('no ack', link.PID_NAMES[token]))
        if token == link.SETUP:
            await self._stage(0)
            await self.spi.write(host.global_addr(host.G_FLAGS_CLR), [F_SETUP])

    async def _bus_reset(self):
        self.resets += 1
        self.events.append(('reset',))
        self.kb.reset()
        for ep in (0, 1):
            await self._flush(ep)
        # Keep self.pending: records end with their status word, so a
        # record read in part before the reset still completes after it.
        await self.spi.write(host.global_addr(host.G_FLAGS_CLR), [F_RESET])

    async def run(self):
        """Poll engine 0's RX FIFO and the flags; never returns."""
        spi = self.spi
        while self.running:
            level = ((await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] >> 2) & 3
            if level:
                self.pending += await spi.read(host.engine_addr(0, host.RX_FIFO), level)
            while self.pending:
                n = self._complete()
                if n is None:
                    break
                words, self.pending = self.pending[:n], self.pending[n:]
                await self._record(words[-1], words[:-1])
            # Records first, then the reset: records read now came before
            # it, and the host's reset recovery keeps new ones from coming
            # before the MCU has seen the reset (pins.PinBus.reset).
            flags = (await spi.read(host.global_addr(host.G_FLAGS)))[0]
            if flags & F_RESET:
                await self._bus_reset()
            for ep in (0, 1):
                await self._stage(ep)

    def _complete(self):
        """Words in the first complete record in pending, or None."""
        first = self.pending[0]
        if first >> 24 == 0 and first >> 8 & 0xFF == link.IN:
            return 1
        for k, w in enumerate(self.pending):
            token = w >> 8 & 0xFF
            if w >> 24 == 0 and token in (link.SETUP, link.OUT) and k == -(-(w & 0xFF) // 4):
                return k + 1
        return None
