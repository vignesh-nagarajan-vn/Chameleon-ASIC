"""Attack on the public draw (docs/draw/README.md section 7): two frames with
the shortest pause that the document or the program allows, all queued before
the first one ends. Not scored. Run it with COCOTB_TEST_MODULES=attack_pairs."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import DrawBench, I2C_PINS, UartLink, UART_RX, uart_sender, rng
from draw_lfast import LfastLink, lfast_sender, LINE_RX, frame as lfast_frame
from draw_links import I2cTargetLink, i2c_controller, pull_up
from draw_ook import OokLink, ook_sender, SLICER
import test_amulet_ascii_chip as amulet
import test_flexray_chip as flexray
import test_maple_bus_chip as maple
import test_miller_chip as miller
import test_tca6408a_chip as tca


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def pair_miller(dut):
    """Three bit times from the end of a frame to the next."""
    b, r = DrawBench(dut, await reset(dut)), rng('pair miller')
    b.drive(miller.RX, 1)
    await miller.receiver(b, miller.RX)
    frames = [miller.frame([r.randrange(256) for _ in range(n)]) for n in (3, 2)]
    await b.wait(20)

    async def send():
        for f in frames:
            at = 0.0
            for p in miller.pauses(f) + [len(f) + 5]:
                await b.wait(p * miller.BIT - at if p * miller.BIT > at else 0.02)
                if p == len(f) + 5:
                    break
                b.drive(miller.RX, 0)
                await b.wait(2.5)
                b.drive(miller.RX, 1)
                at = p * miller.BIT + 2.5
    cocotb.start_soon(send())
    for f in frames:
        got = await miller.received(b, len(f) + 2)
        assert got == f, (got, f)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def pair_lfast(dut):
    """12 bits of pause, the program asks for 20 half bits."""
    b, r = DrawBench(dut, await reset(dut)), rng('pair lfast')
    b.drive(LINE_RX, 0)
    link = await LfastLink(b).open()
    frames = [(4, [r.randrange(256) for _ in range(12)], 1, 0),
              (7, [r.randrange(256) for _ in range(4)], 0, 1)]

    async def send():
        for f in frames:
            await lfast_sender(b, LINE_RX, lfast_frame(*f))
    cocotb.start_soon(send())
    for f in frames:
        header, payload, sleep = await link.receive()
        assert (header >> 1 & 15, payload, header & 1, sleep) == f, (hex(header), payload, f)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def pair_maple(dut):
    """5 us of pause, the receiver needs 3."""
    b, r = DrawBench(dut, await reset(dut)), rng('pair maple')
    pull_up(b, maple.A, maple.B)
    _, rx = await maple.start(b)
    frames, where = maple.frames(r), {maple.ODD: 0, maple.EVEN: 0}

    async def send():
        for f in frames:
            await maple.peripheral(b, f)
            await b.wait(5)
    cocotb.start_soon(send())
    for f in frames:
        got = await maple.receive(b, rx, where)
        assert got == f, (got, f)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def pair_flexray(dut):
    """11 bits of pause, the channel idle delimiter."""
    b, r = DrawBench(dut, await reset(dut)), rng('pair flexray')
    b.drive(flexray.RXD, 1)
    prog = await b.load(2, 'spdif/spdif_rx.cham', 1 / 15)
    await b.spi.write(prog.labels['ring'], [0] * 40)
    await b.spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])
    await flexray.lane(b, 1, host.lane_sync(0b000110, 6))
    await b.start(2)
    frames = [flexray.frame(ident=r.randrange(1, 2048), cycle=r.randrange(64),
                            payload=[r.randrange(256) for _ in range(8)]) for _ in range(2)]
    contents = [f[8 + 3:] for f in frames]
    counts = [-(-len(c) // 32) for c in contents]
    await b.put(2, [counts[0] - 1, counts[1] - 1])
    await b.wait(3)
    for f in frames:
        for level in f + [1] * 11:
            b.drive(flexray.RXD, level)
            await b.wait(flexray.BIT)
    await b.wait(5)
    await b.get(2, 1)
    # Both frames start at the first ring word, so the second one is there.
    words = await b.spi.read(prog.labels['ring'], counts[1])
    got = [w >> k & 1 for w in words for k in range(32)][:len(contents[1])]
    assert got == contents[1], (got, contents[1])


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def pair_ook(dut):
    """Two bits of pause."""
    b, r = DrawBench(dut, await reset(dut)), rng('pair ook')
    link = await OokLink(b, 16.0).open()
    frames = [[1] * 12 + [0] + [r.randrange(2) for _ in range(n)] for n in (30, 27)]

    async def send():
        for f in frames:
            await ook_sender(b, SLICER, f, 16.0)
            await b.wait(32)
    cocotb.start_soon(send())
    for f in frames:
        got = await link.receive(f)
        assert got == f, (got, f)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def pair_uart(dut):
    """Two commands without a pause between any two characters, both ways."""
    b, r = DrawBench(dut, await reset(dut)), rng('pair uart')
    link = await UartLink(b).open(amulet.BAUD)
    data = [v for m in amulet.random_messages(r) for v in amulet.message(*m)]
    rx = link.receive(len(data))
    cocotb.start_soon(link.send(data))
    await uart_sender(b, UART_RX, amulet.BAUD, data)
    got = await rx
    assert got == data, (got, data)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def pair_i2c_target(dut):
    """Two writes and a read with half a bit between STOP and START."""
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('pair i2c')
    address, first, second = 0x20, r.randrange(256), r.randrange(256)
    device = tca.Expander(address, 0)
    link = await I2cTargetLink(b).open(address)
    cocotb.start_soon(link.serve(device, [1]))
    ops = []
    for value in (first, second):
        ops += ['start'] + [('write', v) for v in (address << 1, tca.OUTPUT, value)] + ['stop']
    ops += ['start', ('write', address << 1 | 1), ('read', False), 'stop']
    got = await i2c_controller(b, ops, half=5)
    assert got == [True] * 7 + [second], got
