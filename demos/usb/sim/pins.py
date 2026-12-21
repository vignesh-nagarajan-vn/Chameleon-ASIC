"""Chip pins for the H1 host side: the host's packet bus (PinBus) on two
pin wirings, SplitPins (ui_in in, uo_out out) and SharedPair (one D+/D-
pair on uio[1:0], resolved every clock)."""

import cocotb
import cocotb.utils
from cocotb.triggers import ClockCycles, FallingEdge

from usbsim import link

BIT = 40  # clocks per bit at 1.5 Mbit/s and 60 MHz


class SplitPins:
    """The host drives D- on ui_in[0] and D+ on ui_in[1] and listens to D- on
    uo_out[0] and D+ on uo_out[1]."""

    def __init__(self, dut, spi):
        self.dut, self.spi = dut, spi
        self.drive(link.J)

    def drive(self, sym):
        dp, dm = sym
        self.spi._pin(0, dm)
        self.spi._pin(1, dp)

    def release(self):
        self.drive(link.J)

    def line(self):
        uo = int(self.dut.uo_out.value)
        return ((uo >> 1) & 1, uo & 1)

    def idle(self):
        return True    # the host's wire in this direction is its own


class SharedPair:
    """One D+/D- pair for both directions: D- on uio[0], D+ on uio[1]. Each
    clock the pair shows the host's drive, else the chip's (by its output
    enables), else the low-speed pull-up on D- (USB 2.0 7.1.5.1), which is J.
    Counts clocks where host and chip drive at once. glitch(c, n) inverts
    the pair for n clocks starting c clocks from now, as noise would."""

    def __init__(self, dut):
        self.dut = dut
        self.host = None
        self.value = link.J
        self.conflicts = 0
        self.conflict_at = []   # ns of the first clock of each conflict
        self.chip_clocks = 0
        self.glitch_window = None
        self.clock = 0
        self.chip_driving = False
        self.released_at = None
        self.edges = [(0, link.J)]   # (clock, (D+, D-)) at every change of the pair
        self.turnarounds = []   # clocks from the host's release to the chip's first drive
        cocotb.start_soon(self._resolve())

    def drive(self, sym):
        self.host = sym

    def release(self):
        self.host = None
        self.released_at = self.clock

    def line(self):
        return self.value

    def idle(self):
        return self.value == link.J and not self.chip_driving

    def glitch(self, start, length):
        self.glitch_window = (self.clock + start, self.clock + start + length)

    async def _resolve(self):
        dut = self.dut
        while True:
            await FallingEdge(dut.clk)
            self.clock += 1
            oe, out = int(dut.uio_oe.value) & 3, int(dut.uio_out.value) & 3
            if oe and not self.chip_driving and self.released_at is not None:
                self.turnarounds.append(self.clock - self.released_at)
                self.released_at = None
            self.chip_driving = bool(oe)
            if oe:
                self.chip_clocks += 1
                if self.host is not None:
                    if not self.conflicts or self.clock != self._last_conflict + 1:
                        self.conflict_at.append(int(cocotb.utils.get_sim_time('ns')))
                    self.conflicts += 1
                    self._last_conflict = self.clock
            if self.host is not None:
                dp, dm = self.host
            elif oe:
                dm, dp = out & 1, (out >> 1) & 1
            else:
                dp, dm = link.J
            w = self.glitch_window
            if w and w[0] <= self.clock < w[1] and (dp, dm) in (link.J, link.K):
                dp, dm = dm, dp
            if (dp, dm) != self.value:
                self.edges.append((self.clock, (dp, dm)))
            self.value = (dp, dm)
            dut.uio_in.value = (int(dut.uio_in.value) & ~3) | dm | dp << 1


class PinBus:
    """hostctl's packet bus on chip pins (SplitPins or SharedPair)."""

    def __init__(self, dut, pins, period=BIT):
        self.dut, self.pins, self.period = dut, pins, period
        self.last_error = None
        self.trace = []    # (ns, 'host' or 'device', packet or error)
        self.packets = []  # every packet sent or received without error

    def _log(self, who, what):
        self.trace.append((int(cocotb.utils.get_sim_time('ns')), who, what))

    def drive(self, sym):
        self.pins.drive(sym)

    def line(self):
        return self.pins.line()

    async def _wait_idle(self):
        # USB 2.0 7.1.18: at least 2 bit times of idle (J, nobody else
        # driving) after the previous packet, so the host never talks over
        # the end of a device's packet.
        quiet = 0
        while quiet < 2 * self.period:
            await FallingEdge(self.dut.clk)
            quiet = quiet + 1 if self.pins.idle() else 0

    async def send(self, packet):
        await self._wait_idle()
        self._log('host', link.describe(packet))
        self.packets.append(list(packet))
        t = 0.0
        for sym in link.encode(packet):
            self.drive(sym)
            nxt = t + self.period
            await ClockCycles(self.dut.clk, round(nxt) - round(t))
            t = nxt
        self.pins.release()

    async def receive(self, timeout_bits=18):
        """Wait for the line to leave J, then sample each bit in its middle,
        re-centring on every transition (the receiver of USB 2.0 7.1.15)."""
        clk = self.dut.clk
        for _ in range(timeout_bits * self.period):
            await FallingEdge(clk)
            if self.line() != link.J:
                break
        else:
            self._log('device', 'timeout')
            return None
        symbols, phase, prev = [], 0, self.line()
        for _ in range(200 * self.period):
            await FallingEdge(clk)
            cur = self.line()
            phase += 1
            if cur != prev:
                phase = 1
                prev = cur
            if phase == self.period // 2:
                symbols.append(cur)
                if cur == link.SE0:
                    break
            if phase >= self.period:
                phase = 0
        packet, error = link.decode(symbols)
        self.last_error = error
        self._log('device', error or link.describe(packet))
        if error:
            return None   # a host ignores a damaged packet and times out
        self.packets.append(list(packet))
        return packet

    async def reset(self, recovery_bits=200):
        await self._wait_idle()
        self._log('host', 'bus reset')
        self.drive(link.SE0)
        await ClockCycles(self.dut.clk, 20 * self.period)
        self.pins.release()
        # Reset recovery: a host waits 10 ms before the next packet (USB 2.0
        # 7.1.7.3). Shortened to 200 bit times here, enough for the MCU to
        # see the reset before the next request.
        await ClockCycles(self.dut.clk, recovery_bits * self.period)


