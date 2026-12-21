# H1: Linux enumerates Chameleon as a USB keyboard

Headline demo H1 (PLAN D-30). A Linux kernel in QEMU talks to a USB device through QEMU's `usb-redir` device and a bridge we wrote. The bridge turns each request into USB low-speed packets on the chip's D+ and D- pins, where the chip RTL answers as a keyboard. The judge is software we did not write: the Linux USB core and HID drivers, and sigrok's USB decoders.

```mermaid
flowchart LR
  L[Linux kernel<br/>uhci_hcd, usbhid] --> Q[QEMU usb-redir]
  Q -- usbredir over TCP --> B[usbsim.bridge]
  B --> H[usbsim.hostctl<br/>transactions]
  B -. QMP stop/cont .-> Q
  H --> M[usbsim.device<br/>reference keyboard]
  H -- usbsim.remotebus, TCP --> P[cocotb: D+/D- pair<br/>sim/pins.py]
  P --> C[Chameleon RTL<br/>firmware/usb_dev.cham]
  C -- SPI --> U[MCU<br/>sim/mcu.py]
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
| USB device on the chip (ISA v1.3) | Done, RTL | `sim/test_usb_device_chip.py`: `usbsim.hostctl` enumerates the chip in 5.7 ms of bus time on one shared D+/D- pair (reset, address, device, configuration and string descriptors), configures it and reads the typed key reports from endpoint 1. Firmware `firmware/usb_dev.cham`; the MCU on SPI is `sim/mcu.py` |
| Device checks that must fail | Done | A SETUP with a wrong CRC16 gets no ACK and never reaches the device logic; a reply the host does not ACK goes out again with the same data toggle; NAK before configuration, STALL on an endpoint the keyboard lacks |
| Linux enumerating the chip itself, RTL | Done | `qemu/linux-rtl-run.txt`: Linux 6.8 finds `1209:0001` at 1.5 Mb/s on the chip RTL, binds `usbhid` and `hid-generic`, and the line the chip types arrives on `tty1`. `BUS=chip qemu/run.sh`, about 25 min. Gate level: not run (needs the netlist and cell models) |

## Run it

`make -C demos/usb test`, `sim`, `linux`, `linux-chip` and `figure` run the same steps. The commands:

```bash
python3 -m pytest -q demos/usb/tests        # link layer, sigrok, enumeration (about 1 s)
make -C demos/usb/sim                       # host side and the USB device, chip RTL (Icarus, about 6 min)
make -C demos/usb/sim COCOTB_TEST_MODULES=test_usb_host_chip   # host side only (about 35 s)
demos/usb/qemu/run.sh                       # Linux in QEMU enumerates the reference keyboard
BUS=chip demos/usb/qemu/run.sh              # Linux enumerates the chip RTL (about 25 min)
```

`qemu/run.sh` needs `qemu-system-x86_64`, a static `busybox`, `zstd`, `cpio` and Python 3, and no root. It fetches Ubuntu's 6.8 kernel and its modules with `apt-get download` unless `KERNEL` and `MODULES` point at a kernel image and its module tree. Without KVM it boots under TCG in about 5 seconds. The guest uses a PIIX3 UHCI controller, whose driver is built into Ubuntu's kernel and takes low-speed devices directly. Output goes to `qemu/out/`; `TYPE` sets what the keyboard types.

## Files

| File | Does |
|---|---|
| `usbsim/link.py` | USB 2.0 low-speed packets and line coding. Shares no code with the lane or `tools/chameleon` |
| `usbsim/device.py` | The reference keyboard: descriptors, standard and HID requests, handshakes, data toggles |
| `usbsim/hostctl.py` | Host controller: IN, OUT and SETUP transactions, control transfers, interrupt polling, enumeration in Linux's order |
| `usbsim/usbredir.py` | usbredir wire format (from `usbredirproto.h`, 0.7) and the bridge state machine |
| `usbsim/bridge.py` | `python -m usbsim.bridge`: listens for QEMU on port 4000. `--bus` for the chip, `--qmp` to pause the guest |
| `usbsim/qmp.py` | Stops and restarts the guest's clocks while a slow device works |
| `usbsim/remotebus.py` | The host's bus served by another process: the chip simulation |
| `sim/test_usb_linux.py` | Serves the chip's pins to the bridge; started by `BUS=chip qemu/run.sh` |
| `sim/sigrok_wire.py` | sigrok's USB decoders over every change of the shared pair |
| `figures/wire_svg.py` | `figures/in-transaction.svg`: one IN transaction from the chip's pins |
| `qemu/run.sh` | Builds a busybox initramfs, starts the bridge and QEMU, records what Linux saw |
| `firmware/usb_dev.cham` | The USB device on the chip: four programs, one per engine |
| `sim/pins.py` | The host's packet bus on the chip pins: split pins, or one shared D+/D- pair resolved every clock |
| `Makefile` | One target per step of "Run it", and `figure`, which redraws `figures/in-transaction.svg` from a fresh run |
| `sim/mcu.py` | The host processor of the device: loads the firmware, sleeps on `HOST_IRQ`, reads what engine 0 received, stages replies |
| `sim/test_usb_host_chip.py` | The host side against the chip's lanes |
| `sim/test_usb_device_chip.py` | The host enumerates the chip as a keyboard |

## The USB device on the chip

The device runs on today's chip, ISA v1.3, without `LD` or CRC presets. The split is by deadline. The chip does everything that has a deadline on the bus. The MCU on SPI does the rest, with no deadline. Where a real device would answer a request from descriptors in its own memory, the MCU stages the answer before the host asks for it. [Explainer 10](../../docs/explainers/10-usb-device.md) gives the reasons in plain language.

| Engine | Program | Does |
|---|---|---|
| 0 | `usb_dev` | Reads each token from lane 1. ACKs a SETUP or OUT data packet whose CRC16 is good and pushes it to its RX FIFO. On an IN, tells engine 1 or 2 to send if a reply is staged, else sends NAK. Then waits for the host's ACK and reports it |
| 1 | `usb_dev_ep0` | Holds the staged endpoint 0 reply and sends it when engine 0 says go |
| 2 | `usb_dev_ep1` | Same for endpoint 1, the key reports |
| 3 | `usb_dev_reset` | Sets flag F6 when SE0 lasts 12 bit times: a bus reset, not an end of packet |

Lane 0 sends and lane 1 receives, both on `uio[1:0]`. The crossbar drives the pair only while lane 0 sends, by the lane's `oe`. The test counts clocks where host and chip drive at once; it must be 0.

How it meets the bus rules:

- **Turnaround.** A device must start its reply within 6.5 bit times of the host's end of packet (USB 2.0 7.1.18.1). Engine 0 waits 2 bit times (`nop [19]`), then sends. The reply is already in engine 1's or 2's TX FIFO, so the time to answer does not depend on the MCU. Measured over the 101 replies of the enumeration test: 3.05 to 4.08 bit times. The test fails above 6.5.
- **Missed tokens.** Engine 0's RX FIFO holds 2 words and a SETUP record is 4. While the MCU drains it, engine 0 can miss the next token; the host times out and asks again, as it does after any lost packet. The enumeration test passes with the host's usual 3 tries per transaction.
- **The MCU is slow.** One SPI word costs about 20 bit times. While no reply is staged, the chip answers NAK and the host asks again. Flags F6 (bus reset) and F7 (SETUP seen) make the chip NAK every IN until the MCU has caught up, so a reply staged before a SETUP or a reset cannot go out after it.
- **The MCU sleeps.** Engine 0 raises the host interrupt (`HOST_IRQ`, `uo_out[6]`) at each SETUP or OUT token and with each IN report, engine 3 on a bus reset. The MCU sleeps until then, and once per 1 ms keyboard scan, which also catches a missed interrupt. Raising it at the token, not at the end of the data, lets the MCU read the data words while they arrive. Raised at the end, engine 0 stalled on a full RX FIFO and missed the host's next IN. In the enumeration test the MCU moves 350 SPI frames, against 521 when it polls (`H1_MCU_POLL=1`). Over the whole Linux run it averages 32 frames per ms of bus time; polling runs the SPI bus all the time, at 63.
- **Zero-length packets.** The CRC16 of no data is 0x0000. The replier sends those 16 bits as data instead of `lane crc emit`, so it does not depend on spec review S-03.
- **Lost replies.** If the host does not ACK, engine 0 reports it and the MCU stages the same packet again, with the same data toggle.

Limits, kept on purpose and listed in the firmware: the token CRC5 and the device address are not checked, since there is one device on the bus, and an OUT to any endpoint is ACKed. ISA v1.4 removes the first limit with a CRC5 preset, and `LD` lets the chip answer descriptor requests from program memory without the MCU.

## Linux on the chip RTL

The simulation runs about 30 s of wall time per ms of bus time, and Linux gives a control request 5 s. So the bridge stops the guest's clocks through QMP while the chip works: during each request, each bus reset and each interrupt poll. The guest sees a device that answers at once, and its clocks move only by the poll interval between polls. The simulation also stops between requests: it blocks on the socket, so no clocks pass while the bridge or QEMU thinks.

Two runs with the reference keyboard slowed to 8 s per request show the pause matters: paused, Linux enumerates it and reads the typed line; not paused, Linux reports no device.

What Linux sees is the whole story: QEMU's own probe, SeaBIOS, which configures the keyboard and polls it, then the kernel's enumeration. Three things only showed up at this speed, and are fixed:

- SeaBIOS owns the keyboard first. The keyboard types only once the guest's HID driver sets the LEDs.
- `usbhid` drops reports for 50 ms after it opens the device. The typing delay counts guest time, not wall time. With the reference keyboard slowed to 1.4 s per request, the first key was lost while the delay counted wall time; with guest time, the whole line arrives.
- After a bus reset the host must wait before the next request (10 ms in USB 2.0 7.1.7.3, 200 bit times here), or the MCU can see the reset after the request that followed it.

## Notes

- QEMU handles `SET_ADDRESS` itself and sends `SET_CONFIGURATION` and `SET_INTERFACE` as their own usbredir packets (`hw/usb/redirect.c`). The bridge therefore gives the device its bus address itself when it attaches, and after every port reset.
- The vendor and product IDs are pid.codes' test IDs (`1209:0001`), which are meant for development only.
- The bridge does not announce 64-bit ids, bulk streams or filters to QEMU, so every usbredir header is 12 bytes.
