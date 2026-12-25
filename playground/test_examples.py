"""Check the three v1.4-era examples run by the browser bundle under Node.

The hex printer is compared with the golden model at every clock. sigrok
judges the I2C bus and the three capture lines. Hardcaml's simulator repeats
each run and must give the same pins on every clock. Each case also checks what
the host read back over SPI."""
import base64
import json
import subprocess

from chameleon import asm, model, oracle, sim
from firmware import HEX, HZ


def node(name, settings):
    out = json.loads(subprocess.check_output(
        ["node", "playground/example.mjs", name, json.dumps(settings)], text=True))
    # The same inputs through Hardcaml's own simulator (replay.ml).
    ui, pads = base64.b64decode(out["inputs"]), base64.b64decode(out["outputs"])
    want = subprocess.run(["playground/.build/replay"], input=bytes(b for level in ui for b in (level, 0)), stdout=subprocess.PIPE, check=True).stdout
    assert bytes(b for k, b in enumerate(pads) if k % 4 < 3) == want, "chip.js differs from Hardcaml"
    return out


def check_hex(values, baud):
    js = node("hex", {"values": values, "baud": baud})
    expected = "".join("%04X" % v for v in values)
    assert js["text"] == expected and js["printed"] == len(values), js["text"]
    program, = asm.assemble_file(HEX)
    div = round(HZ / (16 * baud) * 256)
    m = model.Model()
    m.load_program(0, program, start=True, div=div, pull_bits=16, out_right=0)
    for v in values:
        assert m.host_push(0, v)
    n = round((4 + 44 * len(values)) * HZ / baud)  # a digit takes 10.75 bits
    line = sim.run(m, n + 4 * HZ // baud).pin(0, 0)
    tx = js["tx"]
    start = tx.index(1, js["control"])        # the engine's set pins, 1, 1
    actual = tx[start:start + n]
    want = line[line.index(1):][:n]
    assert actual == want, next(i for i, (a, b) in enumerate(zip(actual, want)) if a != b)
    assert m.mem[program.labels["printed"]] == len(values)
    return js, f"{expected} on {n} matching pad clocks, counter {js['printed']}"


def check_i2c(reg, count):
    js = node("i2c", {"reg": reg, "count": count})
    text = "Chameleon read this from an I2C target. "
    data = [ord(text[((reg + k) & 0xFF) % len(text)]) for k in range(count)]
    samples = [c | d << 1 for c, d in zip(js["scl"], js["sda"])]
    packets = [p for _, _, p in oracle.decode("i2c", samples, HZ, {"scl": 0, "sda": 1})]
    kinds = [p[0] for p in packets if p[0] not in ("BITS", "BIT")]
    assert kinds == (["START", "ADDRESS WRITE", "ACK", "DATA WRITE", "ACK",
                      "START REPEAT", "ADDRESS READ", "ACK"]
                     + ["DATA READ", "ACK"] * (count - 1) + ["DATA READ", "NACK", "STOP"]), kinds
    values = [p[1] for p in packets if p[0] in ("ADDRESS WRITE", "ADDRESS READ",
                                                "DATA WRITE", "DATA READ")]
    assert values == [0x50, reg, 0x50] + data, values
    assert [(w >> 1) & 0xFF for w in js["received"][3:]] == data
    return js, f"sigrok: {len(kinds)} I2C events, read {bytes(data)!r}"


def check_capture(text):
    data = list(text.encode())
    js = node("capture", {"bytes": data})
    sent = oracle.uart_bytes(js["sent"], HZ, 1e6)
    stored = oracle.uart_bytes([1] * 8 + js["samples"], HZ / 16, 1e6)
    replay = oracle.uart_bytes(js["replay"][js["replayAt"]:], HZ, 1e6)
    assert sent == stored == replay == data, (sent, stored, replay)
    return js, f"sigrok reads {text!r} on the sent line, the stored samples and the replay"


if __name__ == "__main__":
    for check, args in [(check_hex, ([0xBEEF, 0x2026], 1_000_000)),
                        (check_hex, ([0x0A5], 250_000)),
                        (check_i2c, (0, 2)),
                        (check_i2c, (0xFE, 3)),
                        (check_capture, ("Hi",))]:
        js, message = check(*args)
        print(f"PASS {check.__name__}{args} · {message} · {js['clocks']} clocks, {js['seconds']:.1f} s")
