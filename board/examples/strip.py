# Four WS2812B on UIO0. Engine 0 runs programs/ws2812/ws2812_framebuffer.cham: it plays the
# last three words of the program again and again. A new color is a new word in its memory.
from chameleon import host

WORDS = [
    0x28210101, 0x28220000, 0x6821b00f, 0x30218001, 0x08a46007, 0x08e5200d, 0x08200008,
    0x08e1200d, 0xb8200003, 0x08216002, 0x28220960, 0x20205000, 0x08200001, 0x30618001,
    0x08200004]
CONFIG = {"entry": 0, "wrap_bottom": 0, "wrap_top": 17, "side_count": 1}
RED, YELLOW, GREEN, BLUE, VIOLET = (40, 0, 0), (30, 20, 0), (0, 40, 0), (0, 0, 40), (40, 0, 40)

def pixels(*colors):
    grb = [part for r, g, b in colors for part in (g, r, b)]
    return [int.from_bytes(bytes(grb[k:k + 4]), "big") for k in range(0, 12, 4)]

async def strip():
    await chip.identify()
    await chip.stop(0, clear=True)
    await chip.load(WORDS + pixels(RED, YELLOW, GREEN, BLUE))
    await chip.configure(0, host.cfg_words(CONFIG, 0x100, out_right=False))
    await chip.bidir(0, host.src_engine(0, 0), host.SRC_CONST1)
    tt.clock_project_PWM(32_000_000)        # an engine's tick is 4 clocks: 125 ns
    await chip.start(0)
    print("four lights")
    await chip.write(len(WORDS), pixels(VIOLET, YELLOW, GREEN, BLUE)[:1])
    print("the first one is violet: one word in the chip's memory")
    await chip.stop(0)                      # the lights keep their colors

asyncio.run(strip())
