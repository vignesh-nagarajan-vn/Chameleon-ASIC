"""One rate, one run: the cocotb side of scripts/rates.py.

RATE_SPEC names an entry of SPECS and RATE_VALUE is the setting to try. The
entry changes the rate setting of an existing chip test and runs that test
unchanged, so its outside check decides. The outcome goes to RATE_OUT as JSON.
This module is not in the test list of the Makefile.

A new program needs an entry here, or docs/rates.md lists it as not swept."""

import importlib
import json
import os
from collections import Counter

import cocotb
from cocotb.triggers import FallingEdge, with_timeout

from test import host

MHZ = 60e6            # nominal chip clock (info.yaml clock_hz)
LIMIT_MS = 30         # simulated time after which a run counts as hung


def module(name):
    return importlib.import_module(name)


def engine_div(value):
    """Every engine configuration the test writes uses this DIV (16.8)."""
    real = host.cfg_words
    host.cfg_words = lambda config, div, **kw: real(config, value, **kw)


def div_run(name, test):
    async def run(dut, value):
        engine_div(value)
        await getattr(module(name), test).func(dut)
    return run


def arg_run(name, test, arg, convert=lambda v: v):
    async def run(dut, value):
        await getattr(module(name), test).func(dut, **{arg: convert(value)})
    return run


async def uart_tx(dut, div):
    m = module('test')
    baud = m.CLOCK_HZ * 256 / (8 * div)       # 2 ticks of 4 clocks a bit
    await m.chip_uart_tx_sigrok.func(dut, runs=[(baud, [0x55, 0x00, 0xFF, 0xA3, 0x3C])])


async def can(dut, clocks):
    m = module('test_can_chip')
    m.BIT_CLOCKS, m.BITRATE = clocks, round(m.CLOCK_HZ / clocks)
    await m.chip_can_tx.func(dut)


def usb(test):
    async def run(dut, clocks):
        m = module('test_usb_chip')
        # sigrok reads the line on a stretched time axis, so that its fixed
        # 1.5 Mbit/s matches the faster line.
        m.CLOCK_HZ *= clocks / m.BIT_CLOCKS
        m.BIT_CLOCKS = clocks
        await getattr(m, test).func(dut)
    return run


async def eth10(dut, half):
    m = module('test_eth10_chip')
    m.NS *= m.HALF / half                     # the same stretched time axis
    m.HALF, m.BIT = half, 2 * half
    await m.chip_eth10_frames.func(dut)


# run:      coroutine (dut, value)
# default:  the setting the chip test uses, which must pass
# floor:    the fastest setting the hardware or the bus model accepts
# clocks:   clocks per bit for a value; or `pin`, (port, bit) of a clock to measure
# standard: (rate in Hz, name) when a standard fixes the rate
# both:     also look for the slowest setting that passes
DIV = dict(floor=0x100, step=0x40, unit='DIV', scale=256)
SCK = ('uio_out', 0)


def spec(programs, test, run, default, **kw):
    return dict(programs=programs.split(), test=test, run=run, default=default, **kw)


SPECS = {
    'uart_tx': spec('uart_tx/uart_tx', 'test.chip_uart_tx_sigrok', uart_tx, 0x780,
                    clocks=lambda v: v * 8 / 256, **DIV),
    'uart_rx': spec('uart_rx/uart_rx', 'test_uart_rx_chip.chip_uart_rx_framing_error',
                    arg_run('test_uart_rx_chip', 'chip_uart_rx_framing_error', 'bit_clocks'),
                    60, floor=16, step=1, unit='clocks per bit', scale=1, clocks=lambda v: v),
    'lane_uart': spec('lane_uart/lane_uart_tx lane_uart/lane_uart_rx',
                      'test_lane_chip.chip_lane_uart_loop',
                      arg_run('test_lane_chip', 'chip_lane_uart_loop', 'bit_clocks'),
                      60, floor=2, step=1, unit='LDIV', scale=1, clocks=lambda v: v),
    'spi_controller': spec('spi_controller/spi_controller',
                           'test_spi_controller_chip.chip_spi_controller',
                           div_run('test_spi_controller_chip', 'chip_spi_controller'),
                           0x400, pin=SCK, **DIV),
    'spi_stream': spec('spi_controller/spi_stream',
                       'test_spi_controller_chip.chip_spi_stream',
                       div_run('test_spi_controller_chip', 'chip_spi_stream'),
                       0x400, pin=SCK, **DIV),
    'spi_target': spec('spi_target/spi_target', 'test_spi_target_chip.chip_spi_target',
                       arg_run('test_spi_target_chip', 'chip_spi_target', 'half'),
                       80, floor=1, step=1, unit='clocks per SCK half', scale=1,
                       clocks=lambda v: 2 * v),
    'i2c_controller': spec('i2c_controller/i2c_controller',
                           'test_i2c_controller_chip.chip_i2c_controller',
                           div_run('test_i2c_controller_chip', 'chip_i2c_controller'),
                           0x100, pin=('ui_in', 0), **DIV),
    'i2c_transfer': spec('i2c_controller/i2c_transfer',
                         'test_i2c_controller_chip.chip_i2c_controller_register_read',
                         div_run('test_i2c_controller_chip',
                                 'chip_i2c_controller_register_read'),
                         0x100, pin=('ui_in', 0), **DIV),
    'i2c_target': spec('i2c_target/i2c_target',
                       'test_i2c_target_chip.chip_i2c_target_register_read',
                       arg_run('test_i2c_target_chip', 'chip_i2c_target_register_read', 'half'),
                       80, floor=2, step=1, unit='clocks per SCL half', scale=1,
                       pin=('ui_in', 0)),
    'can_tx': spec('can/can_tx', 'test_can_chip.chip_can_tx', can, 120, floor=2, step=1,
                   unit='LDIV', scale=1, clocks=lambda v: v),
    'can_node': spec('can/can_node_tx can/can_rx', 'test_can_node_chip.chip_can_node_fastest',
                     arg_run('test_can_node_chip', 'chip_can_node_fastest', 'bit'), 60,
                     floor=60, step=1, unit='LDIV', scale=1, clocks=lambda v: v,
                     standard=(1e6, 'ISO 11898-1 classical CAN, the fast end')),
    'can_rx sender': spec('can/can_rx', 'test_can_rx_chip.chip_can_rx_clock_error',
                          arg_run('test_can_rx_chip', 'chip_can_rx_clock_error', 'bits',
                                  lambda v: (v * 120 / 1000,)), 1000, floor=900, step=5,
                          unit='sender bit time, share of nominal', scale=1000,
                          clocks=lambda v: v * 120 / 1000, both=True,
                          standard=(500e3, 'ISO 11898-1 classical CAN at 500 kbit/s, sender rate')),
    'jtag': spec('jtag/jtag', 'test_jtag_chip.chip_jtag',
                 div_run('test_jtag_chip', 'chip_jtag'), 0x400, pin=SCK, **DIV),
    'swd': spec('swd/swd', 'test_swd_chip.chip_swd',
                div_run('test_swd_chip', 'chip_swd'), 0x100, pin=SCK, **DIV),
    'capture_replay': spec('capture_replay/capture capture_replay/replay',
                           'test_capture_replay_chip.chip_capture_replay',
                           div_run('test_capture_replay_chip', 'chip_capture_replay'),
                           0x100, clocks=lambda v: v * 16 / 256, **DIV),
    'ws2812': spec('ws2812/ws2812', 'test_ws2812_chip.chip_ws2812',
                   div_run('test_ws2812_chip', 'chip_ws2812'), 0x1E0,
                   **{**DIV, 'step': 4}, clocks=lambda v: v * 40 / 256, both=True,
                   standard=(800e3, 'WS2812B datasheet, 1.25 us a bit')),
    'ws2812_framebuffer': spec('ws2812/ws2812_framebuffer',
                               'test_ws2812_chip.chip_ws2812_framebuffer',
                               div_run('test_ws2812_chip', 'chip_ws2812_framebuffer'), 0x1E0,
                               **{**DIV, 'step': 4}, clocks=lambda v: v * 40 / 256, both=True,
                               standard=(800e3, 'WS2812B datasheet, 1.25 us a bit')),
    'ps2': spec('ps2/ps2_device', 'test_ps2_chip.chip_ps2_device',
                div_run('test_ps2_chip', 'chip_ps2_device'), 0x3840,
                **{**DIV, 'floor': 0x3000}, both=True,
                pin=('ui_in', 0), standard=(1e6 / 60, 'PS/2, 60 us a clock, the fast end')),
    'usb_ls_tx': spec('usb_ls/usb_ls_tx', 'test_usb_chip.chip_usb_ls_data0',
                      usb('chip_usb_ls_data0'), 40, floor=2, step=1, unit='LDIV', scale=1,
                      clocks=lambda v: v, standard=(1.5e6, 'USB 2.0 low speed')),
    'usb_ls_packets': spec('usb_ls/usb_ls_packets', 'test_usb_chip.chip_usb_ls_packets',
                           usb('chip_usb_ls_packets'), 40, floor=2, step=1, unit='LDIV',
                           scale=1, clocks=lambda v: v, standard=(1.5e6, 'USB 2.0 low speed')),
    'usb_ls_rx': spec('usb_ls/usb_ls_rx', 'test_usb_chip.chip_usb_ls_rx',
                      usb('chip_usb_ls_rx'), 40, floor=2, step=1, unit='LDIV', scale=1,
                      clocks=lambda v: v, standard=(1.5e6, 'USB 2.0 low speed')),
    'usb_ls_rx sender': spec('usb_ls/usb_ls_rx', 'test_usb_chip.chip_usb_ls_rx',
                             arg_run('test_usb_chip', 'chip_usb_ls_rx', 'period',
                                     lambda v: v / 1000), 1000, floor=800, step=5,
                             unit='sender bit time, share of nominal', scale=1000,
                             clocks=lambda v: v * 40 / 1000, both=True,
                             standard=(1.5e6, 'USB 2.0 low speed, sender rate')),
    'eth10_tx': spec('10base_t/eth10_tx', 'test_eth10_chip.chip_eth10_frames', eth10, 3,
                     floor=2, step=1, unit='LDIV', scale=1, clocks=lambda v: 2 * v,
                     standard=(10e6, 'IEEE 802.3 clause 14')),
    'ping sender': spec('ping/ping_answer ping/ping_send',
                        'test_ping_chip.chip_ping_arp_and_echo',
                        arg_run('test_ping_chip', 'chip_ping_arp_and_echo', 'ppm',
                                lambda v: (1000 / v - 1) * 1e6), 1000, floor=700, step=10,
                        unit='sender bit time, share of nominal', scale=1000,
                        clocks=lambda v: 6 * v / 1000, both=True,
                        standard=(10e6, 'IEEE 802.3 clause 14, sender rate')),
}


@cocotb.test()
async def rate_point(dut):
    entry = SPECS[os.environ['RATE_SPEC']]
    value = int(os.environ['RATE_VALUE'])
    edges = []
    if 'pin' in entry:
        port, bit = entry['pin']

        async def watch():
            last = clock = 0
            while True:
                await FallingEdge(dut.clk)
                clock += 1
                word = getattr(dut, port).value
                level = int(word) >> bit & 1 if word.is_resolvable else 0
                if level and not last:
                    edges.append(clock)
                last = level
        cocotb.start_soon(watch())
    out = {'ok': True, 'error': None}
    try:
        await with_timeout(cocotb.start_soon(entry['run'](dut, value)), LIMIT_MS, 'ms')
    except Exception as e:  # any failure of the chip test is a result here
        text = str(e).strip().splitlines()
        out = {'ok': False, 'error': type(e).__name__ + (': ' + text[0] if text else '')}
    if 'pin' in entry:
        periods = Counter(b - a for a, b in zip(edges, edges[1:]))
        out['clocks'] = periods.most_common(1)[0][0] if periods else None
    else:
        out['clocks'] = entry['clocks'](value)
    with open(os.environ['RATE_OUT'], 'w') as f:
        json.dump(out, f)
