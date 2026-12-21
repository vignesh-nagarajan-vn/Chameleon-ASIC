"""Run on a newly reset chip. See bringup/README.md."""

# Checked against echo.cham and loop.cham by test_bringup.py.
ECHO = [0x48020000, 0x40011500, 0x50020000, 0x60020001, 0xf0000000]
LOOP = [0x48020000, 0x40021400, 0x58008303, 0x58028000, 0x48020000,
        0x3002800c, 0x38020008, 0x50020000, 0x58008000, 0xf0000000]


async def receive(chip, engine):
    for _ in range(8):
        words = await chip.pop(engine)
        if words:
            return words
    return []


async def run(chip):
    bus = chip.bus
    failures = []

    def check(label, got, expected):
        if got == expected:
            print("%-20s PASS" % label)
        else:
            failures.append(label)
            print("%-20s FAIL got %s expected %s" % (label, got, expected))

    try:
        version = await chip.identify()
    except ValueError as error:
        print("HOST ID              FAIL", error)
        return False
    print("HOST ID              PASS v%d" % version)

    # Each UI input passes to the matching UO. UO5 repeats UI0 inverted.
    for n in range(6):
        await chip.output(n, 40 + n % 5, n == 5)
    for n in range(6):
        samples = []
        for level in (0, 1, 0):
            await bus.inputs(level << (n % 5))
            samples.append((bus.outputs() >> n) & 1)
        check("UI%d -> UO%d" % (n % 5, n), samples, [1, 0, 1] if n == 5 else [0, 1, 0])

    for n in range(8):
        await chip.output(0, 45 + n)
        samples = []
        try:
            for level in (0, 1, 0):
                await bus.drive(1 << n, level << n)
                samples.append(bus.outputs() & 1)
        finally:
            await bus.drive(0, 0)
        check("UIO%d -> UO0" % n, samples, [0, 1, 0])

        samples = []
        loopback = []
        await chip.bidir(n, 40, 63)
        try:
            for level in (0, 1, 0):
                await bus.inputs(level)
                samples.append((bus.bidir() >> n) & 1)
                loopback.append(bus.outputs() & 1)
        finally:
            await chip.bidir(n, 62)
        check("UI0 -> UIO%d" % n, samples, [0, 1, 0])

        check("UIO%d pad loop" % n, loopback, [0, 1, 0])

    await chip.load(ECHO)
    for e in range(4):
        pattern = 0xa5123456 ^ (1 << e)
        await chip.configure(e, [0, 0x03ff0000, 256, 3])
        await chip.write(0x1404, [1 << e])
        await chip.push(e, [pattern])
        await chip.start(e)
        result = await receive(chip, e)
        active = chip.irq()
        await chip.stop(e, clear=True)
        check("engine %d + IRQ" % e, (result, active, chip.irq()),
              ([pattern ^ 0xffffffff], True, False))
    await chip.write(0x1404, [0])

    await chip.load(LOOP)
    await chip.configure(0, [0, 0x03ff0000, 256, 1])
    for lane, byte in enumerate((0x96, 0x69)):
        await chip.lane(lane, 0, [60 << 8])
        await chip.lane(lane, 6, [0x00030002])  # sync on 1 then 0
        await chip.push(0, [lane, 3 | (byte << 3) | (1 << 11)])
        await chip.start(0)
        check("lane %d loop" % lane, await receive(chip, 0), [byte])
        await chip.stop(0, clear=True)
    check("HOST_STATUS", await chip.read(0x1407), [0])
    return not failures
