"""ARM ITM and DWT packets over UART (SWO) through the chip pins (public draw
#50): sent by the chip as the target and received by it as the probe.
UartLink runs uart_tx and uart_rx."""

import cocotb

from test import reset
from draw_bench import DrawBench, UART_RX, rng, stack, named, refused, uart_options
from draw_trace import BAUD, RATE, sent, received

SIGROK_ID = 'arm_itm'
SIZES = {1: 1, 2: 2, 4: 3}


def software(port, value, size):
    return [port << 3 | SIZES[size]] + list(value.to_bytes(size, 'little'))


def hardware(kind, value, size):
    return [kind << 3 | 4 | SIZES[size]] + list(value.to_bytes(size, 'little'))


def program(r):
    """(bytes, lines) of ARMv7-M packets, from the packet formats of its
    debug appendix."""
    port, number = r.randrange(1, 32), r.randrange(16, 80)
    half, word = r.randrange(1 << 16), r.randrange(1 << 32)
    pc, raw = 0x0800_0000 | r.randrange(1 << 16), r.randrange(0x80, 0x100)
    ticks, late = r.randrange(1, 7), r.randrange(128, 1 << 14)
    comparator, offset = r.randrange(4), r.randrange(1 << 16)
    data = [0] * 5 + [0x80]
    data += software(port, half, 2) + software(port, word, 4) + software(0, raw, 1)
    want = [('software', '%d: 0x%04x' % (port, half)), ('software', '%d: 0x%08x' % (port, word)),
            ('software', '0: 0x%02x' % raw)]
    data += hardware(1, number | 1 << 12, 2) + [ticks << 4]
    want += [('dwt_exc', 'Enter: IRQ %d' % (number - 16)),
             ('timestamp', 'Timestamp: %d (exact)' % ticks)]
    data += hardware(2, pc, 4) + hardware(0, 0x21, 1)
    want += [('dwt_pc', 'PC: 0x%08x' % pc), ('dwt_event', 'DWT events: Cyc CPI')]
    data += hardware(9 + 2 * comparator, offset, 2)
    want.append(('dwt_watchpoint', 'Watchpoint %d: address 0x????%04x' % (comparator, offset)))
    data += hardware(17 + 2 * comparator, half, 2)
    want.append(('dwt_watchpoint', 'Watchpoint %d: Write data 0x%04x' % (comparator, half)))
    data += hardware(1, number | 2 << 12, 2)
    # The mode has a line from the entry to the exit.
    want += [('mode_irq', 'IRQ %d' % (number - 16)), ('dwt_exc', 'Exit: IRQ %d' % (number - 16))]
    data += [0xD0, late & 0x7F | 0x80, late >> 7] + [0x70]
    want += [('timestamp', 'Timestamp: %d (timestamp delayed)' % (ticks + late)),
             ('trace', 'Overflow')]
    return data, want


def check(samples, want):
    got = named(SIGROK_ID, stack([('uart', uart_options(BAUD)), (SIGROK_ID, {'objdump': ''})],
                                 samples, RATE, {'rx': 0}))
    # The decoder has no name for the synchronization packet.
    assert got[0] == ('trace', 'Unhandled sync: 00')
    got = [g for g in got if not g[1].startswith('Unhandled sync')]
    assert got == want, (got, want)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_arm_itm_target_and_negative(dut):
    b, (data, want) = DrawBench(dut, await reset(dut)), program(rng('target'))
    samples = await sent(b, data)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1]))


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_arm_itm_probe_and_negative(dut):
    b, (data, want) = DrawBench(dut, await reset(dut)), program(rng('probe'))
    check(await received(b, data), want)
    fall = [t for t, v in b.edges(UART_RX, b.begin) if not v][0]
    at = fall + (7 * 11 + 3) * 1e6 / BAUD            # bit 2 of the first data byte
    dut._log.info(refused(check, b.samples((UART_RX,), RATE, flip=[(UART_RX, at, at + 4)]), want))
