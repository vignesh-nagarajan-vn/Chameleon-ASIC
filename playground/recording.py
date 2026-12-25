"""The recordings in playground/recordings/: every pin of the chip on every
clock of one RTL chip test, as a list of changes.

After gunzip, a file is a run of entries: the clocks since the last entry (seven
bits a byte, the lowest first, bit 7 set on all but the last), a byte that says
which values change, and the new values. Bits 0 to 5 of that byte are ui_in,
uio_in, uo_out, uio_out, uio_oe and the bits of uo_out that Verilog calls
unknown. The values before the first entry are ui_in = 0x80 and zeros. The last entry changes
nothing and gives the length.

The inputs of clock k go with the outputs before its edge. So what the page's
chip returns for clock k must be the outputs recorded for clock k + 1."""
import gzip
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "recordings"
START = (128, 0, 0, 0, 0, 0)
# The page's chip leaves reset without the two registers that carry rst_n into
# the clock domain, and then waits 8 clocks. Six clocks after the release, a
# recording has engine slots at the same phase.
SKIP = 6


def pack(lines):
    """From the lines of record.v, from SKIP clocks after the reset."""
    first = next(k for k, line in enumerate(lines) if line[0] == "1")
    if any(line[0] != "1" for line in lines[first:]):
        raise SystemExit("record.py: the test resets the chip again. Choose another one")
    if any(line[1:5] != "8000" for line in lines[first:first + SKIP]):
        raise SystemExit("record.py: the test uses the pins right after reset")
    out, last, now = bytearray(), 0, START

    def entry(gap, mask, values):
        while gap > 127:
            out.append(gap & 127 | 128)
            gap >>= 7
        out.extend((gap, mask, *values))

    lines = lines[first + SKIP:]
    for k, line in enumerate(lines):
        ui, uio, drive, oe = (int(line[i:i + 2], 16) for i in (1, 3, 5, 7))
        bits = line[9:]
        unknown = int("".join(str(int(c not in "01")) for c in bits), 2)
        uo = int("".join(c if c in "01" else "0" for c in bits), 2)
        new = (ui, uio, uo, drive, oe, unknown)
        if new != now:
            changed = [i for i in range(6) if new[i] != now[i]]
            entry(k - last, sum(1 << i for i in changed), [new[i] for i in changed])
            last, now = k, new
    entry(len(lines) - last, 0, [])
    return gzip.compress(bytes(out), 9, mtime=0)


def unpack(data):
    """[(clock, (ui_in, uio_in, uo_out, uio_out, uio_oe, unknown))] and the length."""
    data, at, clock, now, out = gzip.decompress(data), 0, 0, list(START), []
    while at < len(data):
        shift = 0
        while True:
            byte = data[at]
            at += 1
            clock += (byte & 127) << shift
            shift += 7
            if byte < 128:
                break
        mask = data[at]
        at += 1
        for i in range(6):
            if mask >> i & 1:
                now[i] = data[at]
                at += 1
        out.append((clock, tuple(now)))
    return out[:-1], clock


def written(entries):
    """What the host wrote over SPI, as [(address, words)] for every frame."""
    frames, bits, last = [], [], START[0]

    def close():
        data = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - 7, 8)]
        if data[:1] == [1] and len(data) >= 7:
            words = [int.from_bytes(bytes(data[i:i + 4]), "big") for i in range(3, len(data) - 3, 4)]
            frames.append((data[1] << 8 | data[2], words))
        bits.clear()

    for _, (ui, *_rest) in entries:
        if ui & 128:
            if not last & 128:
                close()
        elif ui & 64 and not last & 64:
            bits.append(ui >> 5 & 1)
        last = ui
    return frames
