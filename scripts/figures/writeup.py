"""Write-up figures that need no harden: program sizes, the two outside-judge
demos and the verification flow. The flow has no counts, because they change:
docs/evidence.md has them. Run from the repository root:

    PYTHONPATH=tools python scripts/figures/writeup.py

Program sizes come from the assembler on the committed programs. The two
diagrams restate the demo READMEs and PLAN section 16; each box names the
file that backs it.
"""
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from art import Figure, INK, BLUE, TEAL  # noqa: E402

from chameleon import asm  # noqa: E402

GREY = "#5b6b7b"
FILL = {BLUE: "#eaf1fa", TEAL: "#e5f3f0", GREY: "#f1f3f5"}


def words(path):
    progs = asm.assemble_file(path)
    progs = progs if isinstance(progs, list) else [progs]
    return sum(len(p.words) for p in progs)


# Program sizes -------------------------------------------------------------
PROGRAMS = [
    ("Breakpoints in a USB cable (H5)", "programs/usb_break/usb_break.cham"),
    ("Breakpoints on an I2C bus (H5)", "programs/i2c_break/i2c_break.cham"),
    ("Breakpoints on a serial line (H5)", "programs/uart_break/uart_break.cham"),
    ("USB HID keyboard device (H1)", "demos/usb/firmware/usb_dev.cham"),
    ("ARP and ping, receive and answer", "programs/ping/ping_answer.cham"),
    ("ARP and ping, send", "programs/ping/ping_send.cham"),
    ("CAN receive with ACK", "programs/can/can_rx.cham"),
    ("CAN transmit on a shared bus", "programs/can/can_node_tx.cham"),
    ("SWD controller", "programs/swd/swd.cham"),
    ("I2C target", "programs/i2c_target/i2c_target.cham"),
    ("10BASE-T receive", "programs/10base_t/eth10_rx.cham"),
    ("10BASE-T transmit, with a frame", "programs/10base_t/eth10_tx.cham"),
    ("PS/2 device", "programs/ps2/ps2_device.cham"),
    ("I2C controller, any transfer", "programs/i2c_controller/i2c_transfer.cham"),
    ("USB LS tokens and data", "programs/usb_ls/usb_ls_packets.cham"),
    ("SPI target", "programs/spi_target/spi_target.cham"),
    ("USB LS receive", "programs/usb_ls/usb_ls_rx.cham"),
    ("WS2812 frame buffer (LD)", "programs/ws2812/ws2812_framebuffer.cham"),
    ("USB LS transmit", "programs/usb_ls/usb_ls_tx.cham"),
    ("Replay", "programs/capture_replay/replay.cham"),
    ("CAN transmit, no other sender", "programs/can/can_tx.cham"),
    ("Capture (ST)", "programs/capture_replay/capture.cham"),
    ("SPI controller, streaming", "programs/spi_controller/spi_stream.cham"),
    ("UART receive", "programs/uart_rx/uart_rx.cham"),
    ("UART transmit", "programs/uart_tx/uart_tx.cham"),
    ("WS2812", "programs/ws2812/ws2812.cham"),
    ("UART through a lane", "programs/lane_uart/lane_uart_tx.cham"),
    ("JTAG controller", "programs/jtag/jtag.cham"),
]


def programs():
    rows = sorted(((name, words(path)) for name, path in PROGRAMS), key=lambda r: -r[1])
    top = rows[0][1]
    fig = Figure("Program size per protocol   /   words",
                 "tools/chameleon/asm.py on the committed programs   ·   data words included   ·   "
                 "program memory holds 1,024", 96 + 30 * len(rows))
    for i, (name, n) in enumerate(rows):
        y = 84 + 30 * i
        fig.label(24, y + 15, name, size=14)
        fig.box(290, y + 2, 420, 16, "#eff3f7")
        fig.box(290, y + 2, max(2, 420 * n / top), 16, BLUE)
        fig.label(776, y + 15, n, anchor="end", bold=True, size=14)
    fig.save("programs")
    return rows


# Diagrams ------------------------------------------------------------------
def node(fig, x, y, w, h, color, title, lines=()):
    fig.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{FILL[color]}" '
                     f'stroke="{color}" stroke-width="1.5"/>')
    fig.label(x + w / 2, y + 22, title, color, 13.5, "middle", True)
    for i, line in enumerate(lines):
        fig.label(x + w / 2, y + 41 + 16 * i, line, INK, 12, "middle")


def arrow(fig, x1, y1, x2, y2, color=GREY, label=None, both=False):
    fig.parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="1.6" '
                     f'marker-end="url(#a)"{" marker-start=" + chr(34) + "url(#a)" + chr(34) if both else ""}/>')
    if label:
        fig.label((x1 + x2) / 2, min(y1, y2) - 6 if y1 == y2 else (y1 + y2) / 2, label, GREY, 11, "middle")


def defs(fig):
    fig.parts.insert(2, '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                        'markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" '
                        f'fill="{GREY}"/></marker></defs>')


def legend(fig, y, items):
    x = 24
    for color, text in items:
        fig.parts.append(f'<rect x="{x}" y="{y - 11}" width="14" height="14" rx="3" fill="{FILL[color]}" '
                         f'stroke="{color}" stroke-width="1.5"/>')
        fig.label(x + 22, y, text, INK, 12.5)
        x += 30 + 7.2 * len(text)


def chain(fig, y, heading, boxes):
    fig.label(24, y, heading, INK, 14.5, bold=True)
    w, gap, x = 136, 18, 24
    for i, (color, title, lines) in enumerate(boxes):
        node(fig, x, y + 14, w, 84, color, title, lines)
        if i:
            arrow(fig, x - gap + 1, y + 56, x - 2, y + 56, both=True)
        x += w + gap


def judges():
    fig = Figure("Judged by software we did not write",
                 "Three end-to-end demos in simulation   ·   every bit crosses the chip's pins", 484)
    defs(fig)
    chain(fig, 92, "H1   ·   Linux enumerates Chameleon as a USB keyboard   (demos/usb)", [
        (TEAL, "Linux kernel", ["uhci_hcd, usbhid", "reads the typed line"]),
        (TEAL, "QEMU", ["UHCI controller", "usbredir peer"]),
        (GREY, "Bridge", ["tokens, data,", "handshakes"]),
        (GREY, "Verilator", ["D+ and D-", "on uio[1:0]"]),
        (BLUE, "Chameleon RTL", ["lanes: NRZI, stuffing,", "CRC5 and CRC16"]),
    ])
    chain(fig, 216, "H2   ·   GDB debugs a RISC-V core through Chameleon's JTAG   (demos/jtag-gdb)", [
        (TEAL, "GDB", ["load, break,", "step, backtrace"]),
        (TEAL, "OpenOCD", ["remote_bitbang", "driver"]),
        (GREY, "Bit server", ["host SPI driver,", "bits packed in words"]),
        (BLUE, "Chameleon RTL", ["engine 0 runs", "programs/jtag"]),
        (TEAL, "Hazard3", ["RISC-V core,", "JTAG debug module"]),
    ])
    chain(fig, 340, "H4   ·   Linux pings Chameleon over 10BASE-T   (demos/ping)", [
        (TEAL, "ping", ["compares every", "data byte"]),
        (TEAL, "Linux kernel", ["ARP, IPv4, ICMP", "and checksums"]),
        (GREY, "Harness", ["TAP device to", "Manchester edges"]),
        (GREY, "Verilator", ["ui_in[0] and", "uo_out[1:0]"]),
        (BLUE, "Chameleon RTL", ["engine 1 answers,", "engine 0 sends"]),
    ])
    legend(fig, 470, [(TEAL, "Outside software, unmodified"), (GREY, "Glue written for the demo"),
                      (BLUE, "The chip: generated Verilog")])
    fig.save("judges")


def verification():
    fig = Figure("Verification   /   two agents, one specification",
                 "The verification agent never reads hw/ or src/   ·   disagreements become spec rulings", 560)
    defs(fig)
    node(fig, 250, 78, 300, 62, GREY, "Specification",
         ["isa.md, architecture.md, host-interface.md"])
    node(fig, 24, 186, 300, 80, BLUE, "RTL agent", ["Hardcaml source in hw/", "generated Verilog in src/"])
    node(fig, 476, 186, 300, 80, TEAL, "Verification agent",
         ["golden model, assembler, lane model", "written from the specification only"])
    arrow(fig, 330, 140, 200, 184)
    arrow(fig, 470, 140, 600, 184)
    node(fig, 250, 308, 300, 64, GREY, "Lockstep", ["every output, every clock"])
    arrow(fig, 174, 266, 296, 306)
    arrow(fig, 626, 266, 504, 306)
    fig.parts.append(f'<path d="M550 340 H786 V110 H552" stroke="{GREY}" stroke-width="1.6" fill="none" '
                     'stroke-dasharray="5 4" marker-end="url(#a)"/>')
    fig.label(778, 100, "disagreements become V rows in ai-log.md", GREY, 11.5, "end")
    checks = [
        (BLUE, "Expect tests", ["Hardcaml, per", "block"]),
        (BLUE, "Formal", ["lanes, FIFO, all of", "the chip but the core"]),
        (BLUE, "Chip tests", ["through the Tiny", "Tapeout pins"]),
        (BLUE, "Mutation", ["would the tests", "notice a bug?"]),
        (BLUE, "Gate level", ["the chip tests on", "the routed netlist"]),
    ]
    x = 24
    for color, title, lines in checks:
        node(fig, x, 418, 136, 76, color, title, lines)
        x += 154
    fig.label(24, 408, "Checks on the RTL and the layout", INK, 13, bold=True)
    fig.label(24, 528, "Outside judges on the chip's pins:   sigrok protocol decoders   ·   the Linux USB and network stacks   ·"
              "   OpenOCD and GDB", TEAL, 13, bold=True)
    fig.save("verification")


if __name__ == "__main__":
    for name, n in programs():
        print(f"{n:4d}  {name}")
    judges()
    verification()
