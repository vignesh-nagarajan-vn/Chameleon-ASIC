# Reads a TMP102 on I2C: SCL on UIO0, SDA on UIO1, both with a pull-up resistor.
# Engine 0 runs programs/i2c_controller/i2c_transfer.cham.
from chameleon import host

WORDS = [
    0x28000300, 0x28010300, 0x48020000, 0x30010001, 0x0800200d, 0x28010200, 0x28010100,
    0x20010000, 0x20010001, 0x00400000, 0x28010202, 0x00400000, 0x28010101, 0x28030008,
    0x30408001, 0x28010100, 0x20010000, 0x38400001, 0x28010101, 0x0800800e, 0x50020000,
    0x30010001, 0x08002002, 0x28010202, 0x28010100, 0x20010000, 0x00400000, 0x28010200]
CONFIG = {"entry": 0, "wrap_bottom": 2, "wrap_top": 27, "side_count": 0}

async def byte(value, start=0, stop=0, ack=1):
    await chip.push(0, [start << 15 | ((~value & 255) << 1 | (1 - ack)) << 6 | stop << 5])
    for _ in range(20):
        got = await chip.pop(0)
        if got:
            return got[0] >> 1 & 255, not got[0] & 1
    raise OSError("the engine does not answer")

async def thermometer(times=2):
    await chip.identify()
    await chip.stop(0, clear=True)
    await chip.load(WORDS)
    await chip.configure(0, host.cfg_words(CONFIG, 0x100, out_right=False, in_right=False,
                                           pull_bits=16, out_base=1, in_base=1))
    await chip.inputs(0, [host.in_pin_uio(0), host.in_pin_uio(1)])
    for pin in (0, 1):
        await chip.bidir(pin, host.src_engine(0, pin), host.src_engine(0, pin))
    await chip.start(0)
    for _ in range(times):
        _, there = await byte(0x90, start=1)
        await byte(0x00)
        await byte(0x91, start=1)
        high, _ = await byte(0xff, ack=0)
        low, _ = await byte(0xff, stop=1)
        raw = high << 4 | low >> 4
        print("%.2f degrees" % ((raw - 4096 if raw & 2048 else raw) / 16) if there else "nobody answers")
    await chip.stop(0)

asyncio.run(thermometer())
