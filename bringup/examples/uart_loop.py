"""UART through one real pad, received twice. See bringup/README.md.

Engine 0 sends on UIO0. The chip reads its own pad back: engine 1 receives it
with engine timing and engine 2 through lane 1. No wire is needed. A serial
adapter or logic analyzer on UIO0 sees the same line."""
from chameleon import host

# (first address, words, program configuration). Checked against
# programs/uart_tx, uart_rx and lane_uart by test_demoboard_chip.py.
TX = (0x00, [0x28250101, 0x48260000, 0x28620007, 0x30000001, 0x08004003, 0x00240000],
      {"entry": 0, "wrap_bottom": 1, "wrap_top": 5, "side_count": 1})
RX = (0x20, [0x20000000, 0x29020006, 0x38800001, 0x08004022, 0x38800001, 0x0800e027,
             0x38018018, 0x38008001, 0x38018017, 0x20010000, 0x08000020],
      {"entry": 32, "wrap_bottom": 32, "wrap_top": 38, "side_count": 0})
LANE_RX = (0x40, [0x58000001, 0x58008102, 0x58028000, 0x38020008],
           {"entry": 64, "wrap_bottom": 66, "wrap_top": 67, "side_count": 0})


async def setup(chip, baud, clock):
    def div(ticks_per_bit):  # an engine tick is 4 clocks at DIV 1.0
        return round(clock * 256 / (4 * ticks_per_bit * baud))

    for e in range(3):
        await chip.stop(e, clear=True)
    for base, words, _ in (TX, RX, LANE_RX):
        await chip.load(words, base)
    await chip.configure(0, host.cfg_words(TX[2], div(2), pull_bits=8))
    await chip.configure(1, host.cfg_words(RX[2], div(4), autopush=True))
    await chip.configure(2, host.cfg_words(LANE_RX[2], 256, in_right=False,
                                           autopush=True, push_bits=8))
    await chip.lane(1, host.L_DIV, [round(clock * 256 / baud)])
    await chip.lane(1, host.L_CTRL, [host.lane_ctrl(), host.lane_sync(0b10, 2)])

    # Engine 0 pin 0 drives the UIO0 pad. Both receivers read that pad.
    pad = host.in_pin_uio(0)
    await chip.start(0)  # the line idles high before the receivers look
    await chip.bidir(0, host.src_engine(0, 0), host.SRC_CONST1)
    await chip.inputs(1, [pad])
    await chip.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=pad)])
    await chip.start(1)
    await chip.start(2)


async def run(chip, data=b"Hello", baud=115200, clock=10000000):
    await setup(chip, baud, clock)
    engine, lane = [], []
    for n, byte in enumerate(data):
        await chip.push(0, [byte])
        for _ in range(8):
            engine += await chip.pop(1)
            lane += [word & 255 for word in await chip.pop(2)]
            if len(engine) > n and len(lane) > n:
                break
        else:  # a receiver is silent: stop and report
            break
    for e in range(3):
        await chip.stop(e, clear=True)
    await chip.bidir(0, host.SRC_CONST0)  # release the pad
    ok = True
    for name, got in (("engine", engine), ("lane", lane)):
        good = got == list(data)
        ok = ok and good
        print("UART %-15s %s %s" % (name, "PASS" if good else "FAIL", got))
    return ok
