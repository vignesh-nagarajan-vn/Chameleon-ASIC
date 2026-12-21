"""Four engines and both lanes running different protocols at the same time.

Engine 0 sends a USB low-speed packet through lane 0 on uo_out[1:0].
Engine 2 sends UART at 1 Mbaud with engine timing on uo_out[2].
The testbench wires uo_out[2] to ui_in[0], where engine 1 receives the
same UART through lane 1. Engine 3 drives WS2812 LED data on uo_out[3].
Each line is decoded on its own, and the test checks that the four
transfers overlap in time."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host
from test_usb_chip import crc16_usb, packet_words, bits_to_bytes, PID_DATA0

USB_BIT = 40
UART_BIT = 60
NS = CLOCK_HZ / 1e9


def load(folder, name, base):
    return asm.assemble_file(os.path.join(ROOT, 'programs', folder, name + '.cham'),
                             base=base)[0]


def active_span(samples, idle):
    busy = [k for k, v in enumerate(samples) if v != idle]
    return (busy[0], busy[-1]) if busy else None


@cocotb.test()
async def chip_four_protocols_at_once(dut):
    spi = await reset(dut)
    spi._pin(0, 1)  # UART line idles high
    usb = load('usb_ls', 'usb_ls_tx', 0x00)
    rx = load('lane_uart', 'lane_uart_rx', 0x40)
    uart = load('uart_tx', 'uart_tx', 0x80)
    ws = load('ws2812', 'ws2812', 0xC0)
    for p in (usb, rx, uart, ws):
        await spi.write(p.base, p.words)

    for reg, value in [(host.L_DIV, USB_BIT * 256), (host.L_CRC_POLY, 0x8005_0000),
                       (host.L_CRC_INIT, 0xFFFF_0000), (host.L_CRC_XOROUT, 0xFFFF_0000),
                       (host.L_CTRL, 0x610)]:
        await spi.write(host.lane_addr(0, reg), [value])
    await spi.write(host.lane_addr(1, host.L_DIV), [UART_BIT * 256])
    await spi.write(host.lane_addr(1, host.L_SYNC), [host.lane_sync(0b10, 2)])
    await spi.write(host.xbar_out_addr(0),
                    [host.route(host.src_lane(0)), host.route(host.src_lane(0, n=True)),
                     host.route(host.src_engine(2, 0)), host.route(host.src_engine(3, 0))])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])

    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(usb.config(), 0x100, autopull=True, pull_bits=32))
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(rx.config(), 0x100, in_right=False, autopush=True,
                                   push_bits=8))
    await spi.write(host.engine_addr(2, host.CFG0),
                    host.cfg_words(uart.config(), round(CLOCK_HZ / (8 * 1e6) * 256),
                                   pull_bits=8))
    await spi.write(host.engine_addr(3, host.CFG0),
                    host.cfg_words(ws.config(), 0x1E0, out_right=False, autopull=True))
    for e in range(4):
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])

    samples = []

    async def probe():
        while True:
            await FallingEdge(dut.clk)
            uo = int(dut.uo_out.value)
            spi._pin(0, (uo >> 2) & 1)  # UART loopback into lane 1
            samples.append(uo & 0xF)

    probing = cocotb.start_soon(probe())
    await ClockCycles(dut.clk, 400)

    usb_data = [0x12, 0xFF, 0xFF, 0x34]
    uart_data = [0x55, 0xC3]
    grb = [0x10, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70, 0x80]
    # The longest transfer first, so the others start while it runs.
    await spi.write(host.engine_addr(3, host.TX_FIFO),
                    [int.from_bytes(bytes(grb[k:k + 4]), 'big') for k in (0, 4)])
    await spi.write(host.engine_addr(0, host.TX_FIFO), packet_words(PID_DATA0, usb_data))
    await spi.write(host.engine_addr(2, host.TX_FIFO), uart_data)
    await ClockCycles(dut.clk, 9000)
    probing.cancel()

    usb_line = [((s >> 1) & 1) | (s & 1) << 1 for s in samples]  # bit 0 D+, bit 1 D-
    uart_line = [(s >> 2) & 1 for s in samples]
    ws_line = [(s >> 3) & 1 for s in samples]

    # UART, received by lane 1 on engine 1.
    got = await spi.read(host.engine_addr(1, host.RX_FIFO), 2)
    assert [w & 0xFF for w in got] == uart_data, [hex(w) for w in got]

    # WS2812, decoded by pulse width.
    rises = [k for k in range(1, len(ws_line)) if ws_line[k] and not ws_line[k - 1]]
    bits = [1 if ws_line.index(0, r) - r > 625 * NS else 0 for r in rises]
    assert [sum(b << (7 - i) for i, b in enumerate(bits[k:k + 8]))
            for k in range(0, len(bits), 8)] == grb

    spans = {'usb': active_span(usb_line, 0b10), 'uart': active_span(uart_line, 1),
             'ws2812': active_span(ws_line, 0)}
    start = max(s[0] for s in spans.values())
    end = min(s[1] for s in spans.values())
    assert start < end, 'transfers did not overlap: %r' % spans

    if oracle is not None:
        assert oracle.uart_bytes(uart_line, CLOCK_HZ, 1e6) == uart_data
        out = oracle.decode('usb_signalling', usb_line, CLOCK_HZ, {'dp': 0, 'dm': 1},
                            {'signalling': 'low-speed'})
        kinds = [d[0] for _, _, d in out]
        sop, eop = kinds.index('SOP'), kinds.index('EOP')
        bits = [int(d[1]) for _, _, d in out[sop:eop] if d[0] == 'BIT']
        crc = crc16_usb(usb_data)
        assert bits_to_bytes(bits) == [0x80, PID_DATA0] + usb_data + [crc & 0xFF, crc >> 8]
