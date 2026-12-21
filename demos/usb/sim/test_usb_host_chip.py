"""The H1 host side against the chip's lanes, through the pins.

The packets come from demos/usb/usbsim/link.py, which shares no code with
the lanes. The chip runs the existing firmware in programs/usb_ls:

- usb_ls_rx on engine 1 and lane 1 receives what the host sends (a SETUP
  stage DATA0 packet, as Linux's first request): the bytes must match and
  the lane's CRC_OK must be 1.
- usb_ls_tx on engine 0 and lane 0 sends a DATA1 packet, the first 8 bytes
  of the reference device descriptor: PinBus must decode it with no error.

That is the bit level of H1 checked both ways on today's chip. The device
firmware that answers on its own needs ISA v1.4 (LD and ST).
"""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT
from chameleon import asm, host
from usbsim import device, hostctl, link

BIT = 40  # clocks per bit at 1.5 Mbit/s and 60 MHz


class PinBus:
    """hostctl's packet bus on chip pins. The host drives D- on ui_in[0] and
    D+ on ui_in[1] and listens to D- on uo_out[0] and D+ on uo_out[1].
    A real host shares one pair; the chip's crossbar can put both lanes on
    the same uio pins once the device firmware turns the bus around."""

    def __init__(self, dut, spi, period=BIT):
        self.dut, self.spi, self.period = dut, spi, period
        self.drive(link.J)

    def drive(self, sym):
        dp, dm = sym
        self.spi._pin(0, dm)
        self.spi._pin(1, dp)

    def line(self):
        uo = int(self.dut.uo_out.value)
        return ((uo >> 1) & 1, uo & 1)

    async def send(self, packet):
        t = 0.0
        for sym in link.encode(packet):
            self.drive(sym)
            nxt = t + self.period
            await ClockCycles(self.dut.clk, round(nxt) - round(t))
            t = nxt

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
        if error:
            raise AssertionError('chip packet: %s, symbols %r' % (error, symbols))
        return packet

    async def reset(self):
        self.drive(link.SE0)
        await ClockCycles(self.dut.clk, 20 * self.period)
        self.drive(link.J)


def lane_regs(lane, residue=False):
    regs = [(host.L_DIV, BIT * 256), (host.L_CRC_POLY, 0x8005_0000),
            (host.L_CRC_INIT, 0xFFFF_0000), (host.L_CTRL, 0x610)]
    if residue:
        regs += [(host.L_SYNC, host.lane_sync(0x01, 8)), (host.L_CRC_RESIDUE, 0x800D_0000)]
    else:
        regs += [(host.L_CRC_XOROUT, 0xFFFF_0000)]
    return [(host.lane_addr(lane, r), v) for r, v in regs]


@cocotb.test()
async def chip_receives_host_setup(dut):
    spi = await reset(dut)
    bus = PinBus(dut, spi)
    rx = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_ls', 'usb_ls_rx.cham'))[0]
    await spi.write(rx.base, rx.words)
    for addr, value in lane_regs(1, residue=True):
        await spi.write(addr, [value])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0),
                                                             lane1_n=host.in_pin_ui(1))])
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(rx.config(), 0x100, in_right=False, autopush=True,
                                   push_bits=32))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 8 * BIT)

    setup = hostctl.request(0x80, 6, 0x0100, 0, 64)   # GET_DESCRIPTOR device, Linux's first
    packet = link.data_packet(link.DATA0, setup)
    await bus.send(packet)
    await ClockCycles(dut.clk, 6 * BIT)
    words = []
    for _ in range(40):
        level = ((await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2) & 3
        if level:
            words += await spi.read(host.engine_addr(1, host.RX_FIFO), level)
        if len(words) >= 4:
            break
        await ClockCycles(dut.clk, 100)
    got = b''.join(w.to_bytes(4, 'big') for w in words[:2]) + words[2].to_bytes(4, 'big')[-3:]
    assert list(got) == packet, (got.hex(), bytes(packet).hex())
    status = words[3]
    assert status & 0xFF == len(packet), hex(status)
    assert status >> 15 & 1, 'the lane must accept the host CRC16: %#x' % status


@cocotb.test()
async def host_receives_chip_data(dut):
    spi = await reset(dut)
    bus = PinBus(dut, spi)
    tx = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_ls', 'usb_ls_tx.cham'))[0]
    await spi.write(tx.base, tx.words)
    for addr, value in lane_regs(0):
        await spi.write(addr, [value])
    await spi.write(host.xbar_out_addr(0),
                    [host.route(host.src_lane(0)), host.route(host.src_lane(0, n=True))])
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(tx.config(), 0x100, autopull=True, pull_bits=32))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 8 * BIT)

    data = list(device.DEVICE_DESCRIPTOR[:8])
    words = [0x80 | link.DATA1 << 8 | (len(data) - 1) << 16]
    words += [int.from_bytes(bytes(data[k:k + 4]), 'little') for k in (0, 4)]
    receiving = cocotb.start_soon(bus.receive(timeout_bits=400))
    await spi.write(host.engine_addr(0, host.TX_FIFO), words)
    packet = await receiving
    assert packet == link.data_packet(link.DATA1, data), link.describe(packet)
