"""The chip as an I2C target for the public-draw tests, for devices with frames
instead of registers."""

from chameleon import host


async def serve_frames(b, engine, wrote, reply):
    """Host software of i2c_target: `wrote(first, byte)` for each byte from the
    controller, `reply()` gives the bytes of a read."""
    while True:
        word = (await b.get(engine, 1, timeout=1e9))[0]
        if word == host.I2C_TARGET_READ:
            await b.put(engine, reply())
        else:
            wrote(bool(word & 0x100), word & 0xFF)
