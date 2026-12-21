# H1: Linux enumerates Chameleon as a USB keyboard

Headline demo H1 (PLAN D-30). A Linux kernel in QEMU talks to a USB device through QEMU's `usb-redir` device and a bridge we wrote. The bridge turns each request into USB low-speed packets on the chip's D+ and D- pins. The judge is software we did not write: the Linux USB core and HID drivers, and sigrok's USB decoders.

```mermaid
flowchart LR
  L[Linux kernel<br/>uhci_hcd, usbhid] --> Q[QEMU usb-redir]
  Q -- usbredir over TCP --> B[usbsim.bridge]
  B --> H[usbsim.hostctl<br/>transactions]
  H --> M[usbsim.device<br/>reference keyboard]
  H -. pins, cocotb .-> C[Chameleon RTL<br/>lane NRZI, stuffing, CRC]
```

## Status (2026-12-21)

| Piece | State | Evidence |
|---|---|---|
| Link layer: packets, CRC5, CRC16, stuffing, NRZI | Done | `tests/test_link.py`: CRC residues from USB 2.0 8.3.5. `tests/test_sigrok.py`: sigrok's `usb_signalling` and `usb_packet` decoders read 25 random packet sets with no CRC error, and catch a corrupted CRC16 |
| Host transactions, control transfers, enumeration | Done | `tests/test_enumerate.py`: full enumeration, typing, LEDs, stall recovery, lost ACK |
| Reference HID boot keyboard | Done | Same tests, and the Linux run below |
| usbredir bridge to QEMU | Done | `qemu/linux-run.txt`: Linux 6.8 enumerates the keyboard at 1.5 Mb/s, `usbhid` and `hid-generic` bind, and the line it types arrives on `tty1` |
| Host side against the chip's lanes, through the pins | Done for today's firmware | `sim/test_usb_host_chip.py`, 6 tests: lane 1 accepts the host's SETUP DATA0 packet with `CRC_OK`; the host decodes a DATA1 packet from lane 0; both again on one shared D+/D- pair (`uio[1:0]`), where the chip drives only while it sends and never at the same time as the host |
| Checks that must fail | Done | The lane reports a wrong CRC16 (`CRC_OK` 0); the host refuses a chip packet with a one-bit glitch on the wire; the host gives up on a silent bus after 16 to 18 bit times. sigrok reports a corrupted CRC16 |
| USB device firmware on the chip | Not started | Needs ISA v1.4 `LD` for descriptors in program memory, and v1.4 CRC presets for CRC5 tokens. See below |
| Linux enumerating the chip itself (RTL, then gate level) | Not started | Needs the firmware. The bridge already takes any bus with `send`, `receive` and `reset` |

## Run it

```bash
python3 -m pytest -q demos/usb/tests        # link layer, sigrok, enumeration (about 1 s)
make -C demos/usb/sim                       # host side against the chip RTL (Icarus, about 35 s)
demos/usb/qemu/run.sh                       # Linux in QEMU enumerates the reference keyboard
```

`qemu/run.sh` needs `qemu-system-x86_64`, a static `busybox`, `zstd`, `cpio` and Python 3, and no root. It fetches Ubuntu's 6.8 kernel and its modules with `apt-get download` unless `KERNEL` and `MODULES` point at a kernel image and its module tree. Without KVM it boots under TCG in about 5 seconds. The guest uses a PIIX3 UHCI controller, whose driver is built into Ubuntu's kernel and takes low-speed devices directly. Output goes to `qemu/out/`; `TYPE` sets what the keyboard types.

## Files

| File | Does |
|---|---|
| `usbsim/link.py` | USB 2.0 low-speed packets and line coding. Shares no code with the lane or `tools/chameleon` |
| `usbsim/device.py` | The reference keyboard: descriptors, standard and HID requests, handshakes, data toggles |
| `usbsim/hostctl.py` | Host controller: IN, OUT and SETUP transactions, control transfers, interrupt polling, enumeration in Linux's order |
| `usbsim/usbredir.py` | usbredir wire format (from `usbredirproto.h`, 0.7) and the bridge state machine |
| `usbsim/bridge.py` | `python -m usbsim.bridge`: listens for QEMU on port 4000 |
| `qemu/run.sh` | Builds a busybox initramfs, starts the bridge and QEMU, records what Linux saw |
| `sim/` | cocotb test of the host side against the chip, with its own Makefile |

## What the chip firmware has to do

`usbsim/device.py` is the specification for the firmware. These are the points that decide whether it fits the chip:

- **Turnaround.** A device must start its reply within 6.5 bit times of the host's end of packet (USB 2.0 7.1.18.1). At 1.5 Mbit/s and 60 MHz that is 260 clocks, or 65 instruction slots at `DIV` 1.0. Handshakes and data replies are prepared before the token arrives.
- **Two CRCs on one lane.** Tokens carry CRC5, data packets CRC16. ISA v1.4 adds a second CRC preset per lane. `docs/spec-review-v1.4.md` S-02 gives the time budget for switching it after the PID: about 39 clocks.
- **Zero-length packets.** Every control transfer ends with a zero-length DATA1. `programs/usb_ls/usb_ls_tx.cham` needs at least one data byte, and spec review S-03 asks what a CRC reset followed by an emit does.
- **Descriptors.** 18 + 34 + 63 bytes plus three strings, about 50 words of program memory, read with `LD`.
- **Bus sharing.** A real device uses one D+/D- pair for both directions. `shared_pair_both_ways` shows the chip can: lane 0 drives `uio[1:0]` through the crossbar with the lane's `oe` as the output enable, and lane 1 listens to the same pins. The device firmware has to ignore what lane 1 hears while lane 0 sends (its own packet).
- **Bus reset and addresses.** SE0 for more than 2.5 us resets the device to address 0. `SET_ADDRESS` takes effect after its status stage.

## Notes

- QEMU handles `SET_ADDRESS` itself and sends `SET_CONFIGURATION` and `SET_INTERFACE` as their own usbredir packets (`hw/usb/redirect.c`). The bridge therefore gives the device its bus address itself when it attaches, and after every port reset.
- The vendor and product IDs are pid.codes' test IDs (`1209:0001`), which are meant for development only.
- The bridge does not announce 64-bit ids, bulk streams or filters to QEMU, so every usbredir header is 12 bytes.
