"""The H1 host side against the chip's lanes, through the pins.

The packets come from demos/usb/usbsim/link.py, which shares no code with
the lanes. The chip runs the existing firmware in programs/usb_ls:

- usb_ls_rx on engine 1 and lane 1 receives what the host sends (a SETUP
  stage DATA0 packet, as Linux's first request): the bytes must match and
  the lane's CRC_OK must be 1.
- usb_ls_tx on engine 0 and lane 0 sends a DATA1 packet, the first 8 bytes
  of the reference device descriptor: PinBus must decode it with no error.

Then the same both ways on one shared D+/D- pair (uio[0] D-, uio[1] D+), as a
real device wires it, and checks that must fail: a corrupted CRC16 from the
host, a glitch on the wire under a chip packet, and a silent bus.

That is the bit level of H1 checked both ways on today's chip. The device
firmware that answers on its own needs ISA v1.4 (LD and ST).
"""

import os

import cocotb
import cocotb.utils
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT
from chameleon import asm, host
from usbsim import device, hostctl, link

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
        self.chip_clocks = 0
        self.glitch_window = None
        self.clock = 0
        cocotb.start_soon(self._resolve())

    def drive(self, sym):
        self.host = sym

    def release(self):
        self.host = None

    def line(self):
        return self.value

    def glitch(self, start, length):
        self.glitch_window = (self.clock + start, self.clock + start + length)

    async def _resolve(self):
        dut = self.dut
        while True:
            await FallingEdge(dut.clk)
            self.clock += 1
            oe, out = int(dut.uio_oe.value) & 3, int(dut.uio_out.value) & 3
            if oe:
                self.chip_clocks += 1
                if self.host is not None:
                    self.conflicts += 1
            if self.host is not None:
                dp, dm = self.host
            elif oe:
                dm, dp = out & 1, (out >> 1) & 1
            else:
                dp, dm = link.J
            w = self.glitch_window
            if w and w[0] <= self.clock < w[1] and (dp, dm) in (link.J, link.K):
                dp, dm = dm, dp
            self.value = (dp, dm)
            dut.uio_in.value = (int(dut.uio_in.value) & ~3) | dm | dp << 1


class PinBus:
    """hostctl's packet bus on chip pins (SplitPins or SharedPair)."""

    def __init__(self, dut, pins, period=BIT):
        self.dut, self.pins, self.period = dut, pins, period
        self.last_error = None

    def drive(self, sym):
        self.pins.drive(sym)

    def line(self):
        return self.pins.line()

    async def send(self, packet):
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
        if error:
            return None   # a host ignores a damaged packet and times out
        return packet

    async def reset(self):
        self.drive(link.SE0)
        await ClockCycles(self.dut.clk, 20 * self.period)
        self.pins.release()


def lane_regs(lane, residue=False):
    regs = [(host.L_DIV, BIT * 256), (host.L_CRC_POLY, 0x8005_0000),
            (host.L_CRC_INIT, 0xFFFF_0000), (host.L_CTRL, 0x610)]
    if residue:
        regs += [(host.L_SYNC, host.lane_sync(0x01, 8)), (host.L_CRC_RESIDUE, 0x800D_0000)]
    else:
        regs += [(host.L_CRC_XOROUT, 0xFFFF_0000)]
    return [(host.lane_addr(lane, r), v) for r, v in regs]


async def start_rx(spi, p_pin, n_pin):
    """usb_ls_rx on engine 1 and lane 1, lane inputs from the given pins."""
    # At 64, so it can share program memory with usb_ls_tx at 0.
    rx = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_ls', 'usb_ls_rx.cham'), base=64)[0]
    await spi.write(rx.base, rx.words)
    for addr, value in lane_regs(1, residue=True):
        await spi.write(addr, [value])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=p_pin, lane1_n=n_pin)])
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(rx.config(), 0x100, in_right=False, autopush=True,
                                   push_bits=32))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])


async def start_tx(spi, route_addr, oe=False):
    """usb_ls_tx on engine 0 and lane 0, D- and D+ on two pins from
    route_addr. With oe, the pins follow the lane's output enable."""
    tx = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_ls', 'usb_ls_tx.cham'))[0]
    await spi.write(tx.base, tx.words)
    for addr, value in lane_regs(0):
        await spi.write(addr, [value])
    oe_src = host.src_lane(0) if oe else None
    await spi.write(route_addr, [host.route(host.src_lane(0), oe_src=oe_src),
                                 host.route(host.src_lane(0, n=True), oe_src=oe_src)])
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(tx.config(), 0x100, autopull=True, pull_bits=32))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])


async def rx_packet(dut, spi):
    """The bytes and the lane status word usb_ls_rx reports for one packet."""
    words = []
    for _ in range(40):
        level = ((await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2) & 3
        if level:
            words += await spi.read(host.engine_addr(1, host.RX_FIFO), level)
        if words and len(words) >= 2 and words[-1] & 0xFF and len(words) - 1 >= -(-(words[-1] & 0xFF) // 4):
            break
        await ClockCycles(dut.clk, 100)
    status = words[-1]
    count = status & 0xFF
    data = b''.join(w.to_bytes(4, 'big') for w in words[:-1])
    full, rest = divmod(count, 4)
    data = data[:4 * full] + (words[full].to_bytes(4, 'big')[-rest:] if rest else b'')
    return list(data), status


def tx_words(pid, data):
    words = [0x80 | pid << 8 | (len(data) - 1) << 16]
    padded = list(data) + [0] * (-len(data) % 4)
    return words + [int.from_bytes(bytes(padded[k:k + 4]), 'little')
                    for k in range(0, len(padded), 4)]


SETUP = hostctl.request(0x80, 6, 0x0100, 0, 64)   # GET_DESCRIPTOR device, Linux's first
DESCRIPTOR_HEAD = list(device.DEVICE_DESCRIPTOR[:8])


@cocotb.test()
async def chip_receives_host_setup(dut):
    spi = await reset(dut)
    bus = PinBus(dut, SplitPins(dut, spi))
    await start_rx(spi, host.in_pin_ui(0), host.in_pin_ui(1))
    await ClockCycles(dut.clk, 8 * BIT)
    packet = link.data_packet(link.DATA0, SETUP)
    await bus.send(packet)
    got, status = await rx_packet(dut, spi)
    assert got == packet, (bytes(got).hex(), bytes(packet).hex())
    assert status >> 15 & 1, 'the lane must accept the host CRC16: %#x' % status


@cocotb.test()
async def chip_rejects_bad_host_crc(dut):
    """Must fail: one CRC bit wrong, well encoded, and the lane says so."""
    spi = await reset(dut)
    bus = PinBus(dut, SplitPins(dut, spi))
    await start_rx(spi, host.in_pin_ui(0), host.in_pin_ui(1))
    await ClockCycles(dut.clk, 8 * BIT)
    packet = link.data_packet(link.DATA0, SETUP)
    packet[-2] ^= 0x01
    await bus.send(packet)
    got, status = await rx_packet(dut, spi)
    assert got == packet
    assert not status >> 15 & 1, 'CRC_OK must be 0 for a bad CRC16: %#x' % status


@cocotb.test()
async def host_receives_chip_data(dut):
    spi = await reset(dut)
    bus = PinBus(dut, SplitPins(dut, spi))
    await start_tx(spi, host.xbar_out_addr(0))
    await ClockCycles(dut.clk, 8 * BIT)
    receiving = cocotb.start_soon(bus.receive(timeout_bits=400))
    await spi.write(host.engine_addr(0, host.TX_FIFO), tx_words(link.DATA1, DESCRIPTOR_HEAD))
    packet = await receiving
    assert packet == link.data_packet(link.DATA1, DESCRIPTOR_HEAD), bus.last_error


@cocotb.test()
async def shared_pair_both_ways(dut):
    """One D+/D- pair on uio[1:0]: the host sends a SETUP DATA0, releases
    the pair, and the chip answers with a DATA1 on the same wires. The
    chip's lane drives only while it sends, so host and chip never drive
    at once, and the pair returns to J by the pull-up."""
    spi = await reset(dut)
    pair = SharedPair(dut)
    bus = PinBus(dut, pair)
    await start_rx(spi, host.in_pin_uio(0), host.in_pin_uio(1))
    await start_tx(spi, host.xbar_bidir_addr(0), oe=True)
    await ClockCycles(dut.clk, 8 * BIT)
    assert pair.chip_clocks == 0, 'an idle device must not drive the bus'

    packet = link.data_packet(link.DATA0, SETUP)
    await bus.send(packet)
    got, status = await rx_packet(dut, spi)
    assert got == packet and status >> 15 & 1, (bytes(got).hex(), hex(status))

    receiving = cocotb.start_soon(bus.receive(timeout_bits=400))
    await spi.write(host.engine_addr(0, host.TX_FIFO), tx_words(link.DATA1, DESCRIPTOR_HEAD))
    reply = await receiving
    assert reply == link.data_packet(link.DATA1, DESCRIPTOR_HEAD), bus.last_error
    await ClockCycles(dut.clk, 4 * BIT)   # the rest of the EOP: SE0, then J
    driven = pair.chip_clocks
    await ClockCycles(dut.clk, 8 * BIT)
    assert pair.chip_clocks == driven, 'the chip must release the pair after its EOP'
    assert pair.line() == link.J
    assert pair.conflicts == 0, '%d clocks with host and chip both driving' % pair.conflicts
    bits = len(link.encode(reply))
    assert abs(driven - bits * BIT) <= 2 * BIT, (driven, bits * BIT)


@cocotb.test()
async def host_rejects_glitched_chip_packet(dut):
    """Must fail: a one-bit glitch on the shared pair under the chip's
    packet, and the host's decoder refuses the packet."""
    spi = await reset(dut)
    pair = SharedPair(dut)
    bus = PinBus(dut, pair)
    await start_tx(spi, host.xbar_bidir_addr(0), oe=True)
    await ClockCycles(dut.clk, 8 * BIT)
    receiving = cocotb.start_soon(bus.receive(timeout_bits=400))
    await spi.write(host.engine_addr(0, host.TX_FIFO), tx_words(link.DATA1, DESCRIPTOR_HEAD))
    while pair.chip_clocks == 0:
        await FallingEdge(dut.clk)
    pair.glitch(40 * BIT, BIT)     # inside the data bytes
    assert await receiving is None
    assert bus.last_error is not None


@cocotb.test()
async def host_times_out_on_a_silent_bus(dut):
    """Must fail: no device answers, and receive gives up after the bus
    timeout of 16 to 18 bit times (USB 2.0 7.1.19.1), not later."""
    spi = await reset(dut)
    bus = PinBus(dut, SharedPair(dut))
    await ClockCycles(dut.clk, 4 * BIT)
    t0 = cocotb.utils.get_sim_time('ns')
    assert await bus.receive(timeout_bits=18) is None
    waited_bits = (cocotb.utils.get_sim_time('ns') - t0) / (1e9 / 1.5e6)
    assert 16 <= waited_bits <= 18.5, waited_bits
