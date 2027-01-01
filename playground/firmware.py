"""Assemble the actual firmware and encode the static SPI transactions."""
import ast
import contextlib
import io
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.append("formal/ontime")
import gate
import recording
from chameleon import asm, host, serialbreak, wirebreak
from record import TESTS

SOURCE = Path("programs/uart_tx/uart_tx.cham")
HEX = Path("playground/examples/hex_uart.cham")
I2C = Path("programs/i2c_controller/i2c_transfer.cham")
BREAK = Path("programs/i2c_break/i2c_break.cham")
SERIAL = Path("programs/uart_break/uart_break.cham")
CAPTURE = Path("programs/capture_replay/capture.cham")
REPLAY = Path("programs/capture_replay/replay.cham")
I2C_DIV = 0x500        # 20 clocks a tick, SCL about 375 kHz
CAPTURE_DIV = 0x100    # one sample every 16 clocks
BUFFER = 0x200         # capture buffer, clear of both programs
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


def start(engine):
    return host.write_frame(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])


def hex_uart():
    """v1.4 LD and ST: a digit table and a counter in program memory."""
    program, = asm.assemble_file(HEX)
    config = {}
    for rate in RATES:
        div = round(HZ / (16 * rate) * 256)
        words = host.cfg_words(program.config(), div, out_right=False, pull_bits=16)
        config[rate] = {"div": div,
                        "frame": host.write_frame(host.engine_addr(0, host.CFG0), words)}
    return {
        "files": [{"name": HEX.name, "source": HEX.read_text()}],
        "load": host.write_frame(program.base, program.words),
        "config": config, "start": start(0),
        "tx_fifo": host.engine_addr(0, host.TX_FIFO),
        "printed": program.labels["printed"],
    }


def i2c():
    """i2c_transfer on engine 1: SCL on uio[0], SDA on uio[1], read back on
    ui_in[1:0] (the reset crossbar map)."""
    program, = asm.assemble_file(I2C)
    words = host.cfg_words(program.config(), I2C_DIV, out_right=False,
                           in_right=False, pull_bits=16, out_base=1, in_base=1)
    return {
        "files": [{"name": I2C.name, "source": I2C.read_text()}],
        "load": host.write_frame(program.base, program.words),
        "config": host.write_frame(host.engine_addr(1, host.CFG0), words),
        "start": start(1), "div": I2C_DIV,
        "tx_fifo": host.engine_addr(1, host.TX_FIFO),
        "rx_fifo": host.engine_addr(1, host.RX_FIFO),
        "fifo_status": host.engine_addr(1, host.FIFO_STATUS),
    }


def capture_replay():
    """Engine 2 captures ui_in[0] with ST, engine 0 replays it with LD."""
    cap, = asm.assemble_file(CAPTURE)
    rep, = asm.assemble_file(REPLAY, base=len(cap.words))
    cap_cfg = host.cfg_words(cap.config(), CAPTURE_DIV, out_right=False,
                             in_right=False, in_base=0)
    rep_cfg = host.cfg_words(rep.config(), CAPTURE_DIV, out_right=False,
                             out_base=0)
    return {
        "files": [{"name": CAPTURE.name, "source": CAPTURE.read_text()},
                  {"name": REPLAY.name, "source": REPLAY.read_text()}],
        "load": host.write_frame(0, cap.words + rep.words),
        "capture_config": host.write_frame(host.engine_addr(2, host.CFG0), cap_cfg),
        "replay_config": host.write_frame(host.engine_addr(0, host.CFG0), rep_cfg),
        "capture_start": start(2), "replay_start": start(0),
        "capture_fifo": host.engine_addr(2, host.TX_FIFO),
        "replay_fifo": host.engine_addr(0, host.TX_FIFO),
        "irq_mask": host.global_addr(host.G_IRQ_MASK),
        "buffer": BUFFER, "period": 16 * CAPTURE_DIV // 0x100,
    }


def wire():
    """i2c_break on engine 0, with a breakpoint on the first byte that is read
    from register 0 of device 0x48. Upstream SCL and SDA are engine pins 0 and
    1, downstream 2 and 3."""
    program, = asm.assemble_file(BREAK)
    setup = [host.write_frame(program.base, program.words)]
    for k in range(4):
        source = host.src_engine(0, k)
        setup.append(host.write_frame(host.xbar_bidir_addr(k), [host.route(source, oe_src=source)]))
    words = host.cfg_words(program.config(), 0x100, in_base=1, in_right=False, out_base=3, out_right=False)
    setup += [
        host.write_frame(host.xbar_in_addr(0), [host.input_selects([host.in_pin_ui(k) for k in range(4)])]),
        host.write_frame(host.engine_addr(0, host.CFG0), words),
        host.write_frame(host.global_addr(host.G_IRQ_MASK), [1]),
        start(0),
    ]

    def frames(slot):
        return [host.write_frame(address, part) for address, part in wirebreak.writes(*slot)]

    setup += frames(wirebreak.breakpoint(program, 0, 0x48, 0, read=True))
    return {
        "setup": setup, "byte": program.labels["byte"],
        # A step stops at every byte. The last slot does that, as in the demo.
        "step": frames(wirebreak.every_byte(program, wirebreak.SLOTS - 1)),
        "unstep": frames(wirebreak.empty(program, wirebreak.SLOTS - 1)),
        "resume": [host.write_frame(host.engine_addr(0, host.CONTROL), [host.CTRL_STICKY_CLEAR]),
                   host.write_frame(host.global_addr(host.G_FLAGS_SET), [wirebreak.RESUME_FLAG])],
    }


def serial(baud=460_800):
    """uart_break on engines 1 and 2: the sender's line on ui_in[0], the line
    to the receiver on uo_out[0] and the flow control to the sender on
    uo_out[1]. The page arms the slot itself, for the letter that comes."""
    program, = asm.assemble_file(SERIAL)
    setup = [host.write_frame(program.base, program.words)]
    for pin in (0, 1):
        setup.append(host.write_frame(host.xbar_out_addr(pin), [host.route(host.src_engine(2, pin))]))
    for engine, pin, words in zip((1, 2), (0, 1), serialbreak.configs(program, baud)):
        setup += [
            host.write_frame(host.xbar_in_addr(engine), [host.input_selects([host.in_pin_ui(pin)])]),
            host.write_frame(host.engine_addr(engine, host.CFG0), words),
        ]
    setup += [host.write_frame(host.global_addr(host.G_IRQ_MASK), [1 << 2]), start(1), start(2)]
    # The breakpoint is `cmp x, 0x0a00 | letter` and a jump. The letter is the
    # low byte of the first word.
    base, words = serialbreak.pair(program, 0, 10, 0)
    assert serialbreak.pair(program, 0, 10, 0x7E)[1][0] == words[0] | 0x7E
    return {
        "setup": setup, "slot": base, "arm": words,
        "skip": serialbreak.empty(program, 0)[1][:1], "bit": HZ / baud,
        "ring": program.labels["ring"], "places": serialbreak.RING, "hold": program.labels["hold"],
        "clear": host.write_frame(host.engine_addr(2, host.CONTROL), [host.CTRL_STICKY_CLEAR]),
    }


def programs(name, entries):
    """The files of programs/<name>/ that the host loads in a recording, with
    their addresses: every frame that begins with the words of a file."""
    out = []
    for path in sorted(Path("programs", name).glob("*.cham")):
        for base in sorted({a for a, _ in recording.written(entries) if a < 1024}):
            try:
                assembled = asm.assemble_file(path, base)
            except asm.AsmError:                # it does not fit there
                continue
            names = [p.name for p in assembled if (p.base, p.words) in recording.written(entries)]
            if names:
                out.append({"file": str(path), "base": base, "names": names, "source": path.read_text()})
    return out


def replays(out):
    """Every recording, with the test it is from and the programs it loads."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    for path in sorted(recording.FOLDER.glob("*.rec")):
        name, test = path.stem, TESTS[path.stem]
        tree = ast.parse(Path(f"test/test_{name}_chip.py").read_text())
        text, = [ast.get_docstring(f) for f in tree.body if getattr(f, "name", "") == test]
        found = programs(name, recording.unpack(path.read_bytes())[0])
        if not found:
            raise SystemExit(f"firmware.py: {path} does not load the program of today. Run record.py {name}")
        shutil.copy(path, out)
        about = re.sub(r"\s+", " ", text)
        (out / f"{name}.json").write_text(json.dumps(
            {"test": test, "about": about, "programs": found}, ensure_ascii=False) + "\n")


def late(start):
    """What the timing gate says about a start of the editor, with the editor's settings and pins: a sentence
    for each wait that can hold up an edge or lose a word and that nobody allowed."""
    settings = {re.sub("([A-Z])", lambda m: "_" + m[1].lower(), k): v for k, v in start["settings"].items()}
    settings["div"] /= 256
    a = gate.arguments("").parse_args([start["file"], "--plain", "--set", *(f"{k}={float(v) if k == 'div' else int(v)}" for k, v in settings.items())])
    with contextlib.redirect_stdout(io.StringIO()):
        judged = gate.Judged(a)
    if judged.code == 2:
        raise SystemExit(f"firmware.py: the timing gate cannot follow {start['file']}")
    return [gate.reason(w, Path(start["file"]).name) for w in judged.late]


if __name__ == "__main__":
    data = image()
    data["examples"] = {"hex": hex_uart(), "i2c": i2c(), "capture": capture_replay(), "wire": wire(),
                        "serial": serial()}
    Path("playground/dist/program.json").write_text(json.dumps(data) + "\n")
    # The programs that the editor starts from, with their sources.
    starts = json.loads(Path("playground/starts.json").read_text())
    for start in starts:
        start["source"] = Path(start["file"]).read_text()
        start["late"] = late(start)
    Path("playground/dist/starts.json").write_text(json.dumps(starts, ensure_ascii=False) + "\n")
    replays(Path("playground/dist/replays"))
