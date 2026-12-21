"""USB low-speed host side for the H1 demo (docs/PLAN.md D-30).

link     packets, CRC5 and CRC16, bit stuffing, NRZI, written from USB 2.0
device   the reference HID keyboard the chip firmware has to match
hostctl  transactions, control transfers and enumeration over a packet bus
usbredir the usbredir protocol, so QEMU's usb-redir device sees the keyboard
bridge   the command-line bridge between QEMU and a device
"""
