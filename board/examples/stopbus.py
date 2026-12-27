# Stops a live I2C bus from the Python prompt. The microcontroller is the bus controller on
# UIO0 (SCL) and UIO1 (SDA). A TMP102 thermometer is on UIO2 (SCL) and UIO3 (SDA), and the
# chip is all that joins them. It runs programs/i2c_break/i2c_break.cham.
from chameleon import host

WORDS = [
    0x28000f00, 0x28010f00, 0x680000dc, 0x4001c400, 0x20000000, 0x28010101, 0x28020000, 0x700000dd,
    0x28030007, 0x40010c00, 0x28010300, 0x20010000, 0x38000001, 0x40008000, 0x90000003, 0x98000300,
    0x20002000, 0x0800c030, 0x0800800b, 0x28010101, 0x700200e4, 0x680000dd, 0x0800203c, 0xb8000001,
    0x08016023, 0x680000e4, 0x700000df, 0x700000e1, 0x680000de, 0xa8000008, 0x700000e0, 0x28020002,
    0x700000dd, 0x1000008b, 0x08000028, 0x100000ab, 0x1000008b, 0x680000e3, 0x80000001, 0x700000e3,
    0x40009000, 0x90000001, 0x0801602c, 0x28c10202, 0x10000084, 0x0800c030, 0x28c10101, 0x08000008,
    0x0800c436, 0x20000000, 0x08000005, 0x100000a5, 0x100000a0, 0x28c10404, 0x28010808, 0x100000a5,
    0x100000a0, 0x28010800, 0x100000a5, 0x08000004, 0x28010800, 0x100000a8, 0x28010400, 0x20010002,
    0x100000a8, 0x28010808, 0x100000a8, 0x28c10404, 0x680000e4, 0x700000de, 0x28020000, 0x700000e3,
    0x1000008b, 0x28020002, 0x4000d000, 0x90020001, 0x08016051, 0x680080de, 0x90020001, 0x08016053,
    0x28020001, 0x700000dd, 0x08000028, 0x28c10202, 0x28010100, 0x20010000, 0x20000000, 0x28c10101,
    0x28010200, 0x40010c00, 0x28030007, 0x10000095, 0x0800805b, 0x700200e4, 0x100000ab, 0x680200e4,
    0x38018018, 0x40015100, 0x28030007, 0x30010001, 0x08002067, 0x28010202, 0x08000068, 0x28010200,
    0x00c00000, 0x10000084, 0x0800c07e, 0x28c10101, 0x08008063, 0x29010200, 0x10000084, 0x0800c07e,
    0x28010101, 0x680080e3, 0x80020001, 0x700080e3, 0x90000002, 0x0801607a, 0x28010808, 0x10000095,
    0x28010800, 0x08000059, 0x10000095, 0x28020002, 0x700000dd, 0x08000008, 0x28010200, 0x0800c433,
    0x20000000, 0x28010101, 0x10000095, 0x08000005, 0x28010100, 0x20010000, 0x40008000, 0x90000003,
    0x98000300, 0x20002000, 0x18000000, 0x680200e4, 0x38018018, 0x40015100, 0x28030007, 0x30008001,
    0x10000095, 0x0800808f, 0x28010800, 0x10000095, 0x18000000, 0x680000dc, 0x20005000, 0x28010400,
    0x20010002, 0x680000dc, 0x20005000, 0x40008000, 0xb0000003, 0x38008001, 0x28c10404, 0x18000000,
    0x28010400, 0x0800c8a5, 0x0800c0a1, 0x28010101, 0x20010002, 0x20020000, 0x1801c000, 0x28010101,
    0x680000dc, 0x20005000, 0x18000000, 0x680000de, 0xa8000008, 0x680080e1, 0x98030000, 0x700080e2,
    0x680080df, 0x98010001, 0x680080e3, 0x700100e5, 0x680080e0, 0xa0030000, 0xb8020200, 0x0801a0bb,
    0x28020100, 0x700000e2, 0x080000bf, 0x680080e1, 0x80020001, 0x900200ff, 0x700080e1, 0x680080e3,
    0x080000c4, 0x00000000, 0x00000000, 0x00000000, 0x080000c8, 0x00000000, 0x00000000, 0x00000000,
    0x080000cc, 0x00000000, 0x00000000, 0x00000000, 0x080000d0, 0x00000000, 0x00000000, 0x00000000,
    0x080000d3, 0x60020001, 0x20013008, 0x40010c00, 0x680000e4, 0x680080e5, 0x38010010, 0x680080e3,
    0x38010008, 0x38008008, 0x50000000, 0x18000000, 0x0000004b, 0x00000000, 0x00000000, 0x00000000,
    0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000]
CONFIG = (0x00000000, 0x00e50000, 0x00000100, 0x00130000)
SLOT, HIT, KEY, BYTE, HALFBIT = 192, 209, 229, 228, 220    # labels of the program
DEVICE = 0x48
scl, sda = tt.pins.pin_uio0, tt.pins.pin_uio1
transfer = None                                         # a reading that is not finished


def do(job):
    return asyncio.run(job)


def rule(device, register, read, index):
    """A breakpoint is four instructions: compare two registers, and jump."""
    return [0xB8000000 | (device << 1 | read) << 8 | register, 0x08016000 | SLOT + 4,
            0xB8020000 | index, 0x08014000 | HIT]


async def quick(frame):
    # The SPI of bringup/, but on the pins themselves: the program has 230 words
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


async def begin():
    bus.xfer = quick
    await chip.identify()
    await chip.stop(0, clear=True)
    await chip.load(WORDS)
    await chip.write(HALFBIT, [12])                     # 4.8 us at 10 MHz
    await chip.inputs(0, [host.in_pin_uio(k) for k in range(4)])
    for k in range(4):
        await chip.bidir(k, host.src_engine(0, k), host.src_engine(0, k))
    await chip.write(host.X_FILTER_UI, [0, 0x924])      # the four wires have to be steady for 8 clocks
    await chip.write(host.global_addr(host.G_IRQ_MASK), [1])
    await chip.configure(0, CONFIG)
    await chip.start(0)


async def arm(words):
    await chip.write(SLOT, [0x08000000 | SLOT + 4])     # off, while the other three change
    await chip.write(SLOT + 1, words[1:])
    await chip.write(SLOT, words[:1])


def high():
    scl.value(1)
    while not scl.value():                              # somebody holds the clock: wait for it
        yield


def send(byte):
    for i in range(8):
        sda.value(byte >> 7 - i & 1)
        yield from high()
        scl.value(0)
    sda.value(1)
    yield from high()
    answered = not sda.value()
    scl.value(0)
    return answered


def receive(more):
    byte = 0
    for _ in range(8):
        yield from high()
        byte = byte << 1 | sda.value()
        scl.value(0)
    sda.value(not more)
    yield from high()
    scl.value(0)
    sda.value(1)
    return byte


def start():
    sda.value(1)
    yield from high()
    sda.value(0)
    scl.value(0)


def reading():
    """As any I2C controller does it: point to register 0, start again, read two bytes."""
    yield from start()
    there = yield from send(DEVICE << 1)
    if there:
        yield from send(0)
        yield from start()
        yield from send(DEVICE << 1 | 1)
        first = yield from receive(True)
        second = yield from receive(False)
    sda.value(0)
    yield from high()
    sda.value(1)
    return first << 4 | second >> 4 if there else None


def on():
    """Lets the bus run until the reading is over or a breakpoint stops it."""
    global transfer
    try:
        while not chip.irq():
            next(transfer)
    except StopIteration as end:
        transfer, raw = None, end.value
        if raw is None:
            print("Nobody answers.")
        else:
            print("The controller reads %.2f degrees." % ((raw - 4096 if raw & 2048 else raw) / 16))
        return
    key, byte = do(chip.read(KEY))[0], do(chip.read(BYTE))[0]
    print("The bus stands still, SCL is %s. Device 0x%02x, register %d: the byte is %d."
          % ("high" if scl.value() else "low", key >> 9, key & 255, byte))


def read():
    global transfer
    transfer = transfer or reading()
    on()


def stop(device=DEVICE, register=0, index=0):
    do(arm(rule(device, register, 1, index)))
    print("Breakpoint: device 0x%02x, register %d, byte %d of a reading." % (device, register, index))


def clear():
    do(arm([0x08000000 | SLOT + 4, 0, 0, 0]))


def go(byte=None):
    if not chip.irq():
        print("The bus is not stopped.")
        return
    if byte is not None:
        do(chip.write(BYTE, [byte & 255]))
    do(chip.write(host.engine_addr(0, host.CONTROL), [host.CTRL_STICKY_CLEAR]))
    do(chip.write(host.global_addr(host.G_FLAGS_SET), [1]))
    on()


for pin in (scl, sda):
    pin.init(pin.OPEN_DRAIN, pull=pin.PULL_UP, value=1)
for pin in (tt.pins.pin_uio2, tt.pins.pin_uio3):         # without a thermometer nobody else pulls them up
    pin.init(pin.IN, pull=pin.PULL_UP)
do(begin())
read()
stop()
read()
if transfer:
    print("This is the prompt, and the bus still waits. Now go() lets it run, go(91) changes the byte.")
