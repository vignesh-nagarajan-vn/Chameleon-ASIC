# TITLE
# The compiler of tools/chameleon/protogen wrote PROGRAM and SETUP from the data sheet.
# Engine 0 and lane 0 send on UIO0. Engine 1 and lane 1 listen to the same pin.
from binascii import a2b_base64
from struct import unpack

PROGRAM = ()
SETUP = ()
FRAMES = ()
VALUES, USERS = 0, 0

async def quick(frame):
    # The SPI of bringup/, but on the pins themselves: a program has up to 700 words
    pins = tt.pins
    select, clock, out, back = pins.pin_ui_in7, pins.pin_ui_in6, pins.pin_ui_in5, pins.pin_uo_out7
    answer = bytearray(len(frame))
    select.value(0)
    for i, byte in enumerate(frame):
        got = 0
        for shift in range(7, -1, -1):
            out.value(byte >> shift & 1)
            clock.value(1)
            got = got << 1 | back.value()
            clock.value(0)
        answer[i] = got
    select.value(1)
    return answer

async def protocol():
    tt.clock_project_PWM(60_000_000)
    bus.xfer = quick
    await chip.identify()
    code = [w for line in PROGRAM for w in unpack(">%dI" % (len(line) * 3 // 16), a2b_base64(line))]
    await chip.load(code)
    for address, words in SETUP:
        await chip.write(address, words)
    for frame in FRAMES:
        await chip.write(VALUES, frame)
        await chip.push(0, [len(frame) - USERS])
        print("The chip sends", *frame)
        since, got = time.ticks_ms(), []
        while not got and time.ticks_diff(time.ticks_ms(), since) < 1500:
            got = await chip.pop(1)
        if got:
            at, end = got[0] & 65535, got[0] >> 16
            got = await chip.read(at, end - at)
        print("its own receiver reads", *got or ["nothing"], end="  ")
        print("PASS" if tuple(got) == frame else "FAIL")
        while not await chip.pop(0):
            pass

asyncio.run(protocol())
del PROGRAM, SETUP, FRAMES, protocol, quick, bus, chip      # room for the next one
__import__("gc").collect()
