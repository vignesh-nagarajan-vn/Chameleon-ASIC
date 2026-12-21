"""Assemble the actual firmware and encode the static SPI transactions."""
import json
from pathlib import Path

from chameleon import asm, host

SOURCE = Path("programs/uart_tx/uart_tx.cham")
HZ = 60_000_000
RATES = (1_000_000, 500_000, 250_000, 115_200)


def image():
    program, = asm.assemble_file(SOURCE)
    address = host.engine_addr(0, host.CFG0)
    config = {}
    for rate in RATES:
        div = round(HZ / (8 * rate) * 256)
        frames = []
        for pin in range(6):
            words = host.cfg_words(program.config(), div, pull_bits=8,
                                   side_base=pin, out_base=pin)
            frames.append(host.write_frame(address, words))
        config[rate] = {"div": div, "frames": frames}
    return {
        "hz": HZ, "source": SOURCE.read_text(), "config": config,
        "load": host.write_frame(program.base, program.words),
        "start": host.write_frame(host.engine_addr(0, host.CONTROL), [host.CTRL_START]),
        "fifo": host.write_frame(host.engine_addr(0, host.TX_FIFO), []),
    }


if __name__ == "__main__":
    Path("playground/dist/program.json").write_text(json.dumps(image()) + "\n")
