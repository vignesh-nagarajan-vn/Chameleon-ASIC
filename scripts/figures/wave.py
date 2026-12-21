"""Read falling-edge pin levels from fst2vcd (Icarus tb.v)."""
import re
import sys
from pathlib import Path

from chameleon import oracle
from art import Figure, BLUE, TEAL, AMBER


def samples(path):
    names = {}
    values = dict(uo_out=0, uio_out=0, uio_oe=0, ui_in=0)
    with path.open("rb") as f:
        for raw in f:
            if raw.startswith(b"$var"):
                _, _, _, code, name, *_ = raw.split()
                names[code] = name.decode()
            if raw.startswith(b"$scope module user_project"):
                break
        for raw in f:
            if raw.startswith(b"$enddefinitions"):
                break
        fall = b"0" + next(k for k, v in names.items() if v == "clk") + b"\n"
        for raw in f:
            if raw == fall:
                yield tuple(values.values())
            elif raw[:1] == b"b" and raw[-3:-2] == b" ":
                signal = names.get(raw[-2:-1])
                if signal in values and raw[1:-3].isdigit():
                    values[signal] = int(raw[1:-3], 2)


def number(file, pattern):
    return int(re.search(pattern, Path("test", file).read_text())[1].replace("_", ""))


hz = 1e12 / number("test.py", r"CLOCK_PS = ([\d_]+)")
baud = number("test.py", r"runs = \[\(([\d_]+)")
rate = number("test_can_chip.py", r"BITRATE = ([\d_]+)")
tx = number("test.py", r"TX_BIT = (\d+)")
for protocol, case, decoder, pins, options in [
    ("uart", "uart_tx_sigrok", "uart", ["tx"], {"baudrate": baud}),
    ("spi", "spi_controller", "spi", ["clk", "mosi", "miso", "cs"], {}),
    ("i2c", "i2c_controller", "i2c", ["scl", "sda"], {}),
    ("usb", "usb_ls_data0", "usb_signalling", ["dp", "dm"], {"signalling": "low-speed"}),
    ("can", "can_tx", "can", ["can_rx"], {"nominal_bitrate": rate}),
]:
    trace = []
    for out, io, oe, ui in samples(Path(sys.argv[1], f"chip_{case}.vcd")):
        trace.append({
            "uart": (out >> tx) & 1,
            "spi": (io & 3) | (ui & 4) | ((io | ~oe) & 8),
            "i2c": ui & 3,
            "usb": ((out & 1) << 1) | ((out >> 1) & 1),
            "can": out & 1,
        }[protocol])
    # Start at idle after reset, avoiding the initial output routing change.
    if protocol in ("can", "uart", "usb", "i2c"):
        trace = trace[trace.index({"usb": 2, "i2c": 3}.get(protocol, 1)):]
    events = oracle.decode(decoder, trace, hz, {p: i for i, p in enumerate(pins)}, options)

    fields = []
    if protocol == "uart":
        title = f"UART transmit   /   {baud:,} baud"
        for a, b, (_, _, (value, valid)) in [e for e in events if e[2][0] == "FRAME"][:5]:
            assert valid
            fields.append((a, b, f"0x{value:02X}"))
    elif protocol == "spi":
        title = "SPI controller   /   MOSI → target   ·   MISO → controller"
        fields = [(a, b, f"MOSI 0x{d[1]:02X}    MISO 0x{d[2]:02X}")
                  for a, b, d in events if d[0] == "DATA"]
    elif protocol == "i2c":
        title = "I²C controller   /   resolved bus with clock stretching"
        for a, b, (kind, value) in events:
            if kind in ("ADDRESS WRITE", "DATA WRITE"):
                fields.append((a, b, f"{kind.title()}  0x{value:02X}"))
            elif kind in ("ACK", "NACK"):
                fields.append((a, b, kind))
    elif protocol == "usb":
        pins = ["D+", "D−"]
        title = "USB low speed   /   packet start"
        bits = [(a, b, int(v)) for a, b, (k, v) in events if k == "BIT"]
        for i, label in enumerate(["SYNC", "PID", "Payload", "Payload"]):
            byte = bits[i * 8:i * 8 + 8]
            value = sum(v << j for j, (_, _, v) in enumerate(byte))
            fields.append((byte[0][0], byte[-1][1], f"{label}  0x{value:02X}"))
        assert any(d[0] == "STUFF BIT" for _, _, d in events)
    else:
        pins = ["TX"]
        title = f"CAN transmit   /   {rate:,} bit/s   ·   header and payload"
        (_, _, (_, ident, _, dlc, data)), = events
        annotations = oracle.decode(decoder, trace, hz, {"can_rx": 0}, options, True)
        for a, b, (kind, _) in annotations:
            if kind == 3:
                fields.append((a, b, f"ID 0x{ident:X}"))
            elif kind == 10:
                fields.append((a, b, f"DLC {dlc}"))
            elif kind == 0:
                fields.append((a, b, f"0x{data[len(fields)-2]:02X}"))
        assert len(fields) == dlc + 2, annotations

    pad = (fields[-1][1] - fields[0][0]) // 12
    if protocol == "i2c":
        pad *= 2
    start = max(0, fields[0][0] - pad)
    end = min(len(trace)-1, fields[-1][1] + pad)
    scale = 676 / (end - start)

    def x(i):
        return round(90 + (i - start) * scale, 2)

    base = 120 + 51 * len(pins)
    fig = Figure(title, f"chip_{case}   /   sigrok {decoder}   /   elapsed time (µs)", base + 42)
    for j, (a, b, label) in enumerate(fields):
        color = BLUE if j % 2 == 0 else TEAL
        fig.box(x(a), 78, x(b)-x(a), base-78, "#edf4fb" if j % 2 == 0 else "#e3f6f1")
        fig.box(x(a), 78, x(b)-x(a), 3, color)
    for j, (a, b, label) in enumerate(fields):
        size = 13 if x(b)-x(a) < 60 else 15
        fig.label((x(a)+x(b))/2, 101, label, BLUE if j % 2 == 0 else TEAL, size, "middle", True)
    for j, name in enumerate(pins):
        y = 118 + 51 * j
        fig.label(24, y+18, name.upper(), bold=True)
        path = []
        prev = None
        for i in range(start, end+1):
            bit = (trace[i] >> j) & 1
            if bit != prev:
                path.append(("M" if prev is None else "H") + f"{x(i)}" +
                            (" " if prev is None else "V") + str(y + 27*(1-bit)))
                prev = bit
        fig.line("".join(path) + f"H{x(end)}")
    fig.line(f"M90 {base}h676", "#91a0af", 1)
    for k in range(6):
        delta = round((end-start)*k/5)
        pos = x(start+delta)
        fig.line(f"M{pos} {base}v6", "#91a0af", 1)
        fig.label(pos, base+24, f"{delta * 1e6 / hz:.2f}", size=13, anchor="middle")
    fig.save("trace-" + protocol)
