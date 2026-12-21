# The USB device: who does what, and why

Headline demo H1 is a Linux kernel enumerating Chameleon as a USB keyboard. This note explains how the device is split between the chip and its host processor, and how each part is checked. The code is in `demos/usb/`; its README has the commands and results.

## The deadline decides the split

USB gives a device very little time and asks it for a lot of data. A low-speed device must start its reply within 6.5 bit times of the host's packet, about 4.3 us. It must also answer descriptor requests: 115 bytes of descriptors plus three strings, sent 8 bytes at a time.

On today's chip (ISA v1.3) an engine cannot read program memory as data, so the descriptors cannot live on the chip. That is what `LD` in v1.4 adds. So the work is split by deadline:

- **The chip** does everything with a deadline: it reads each token, ACKs good data, NAKs an IN when it has nothing to send, and sends a staged reply at once.
- **The host processor** (an MCU on SPI) does everything without one: it reads what arrived, works out the device's answer and stages it in a TX FIFO before the host asks for it.

This is the same split a USB peripheral on a microcontroller has: the peripheral handles the bus, the CPU handles requests.

| Engine | Job |
|---|---|
| 0 | Reads tokens from lane 1. ACKs a SETUP or OUT whose CRC16 is good. On an IN, tells engine 1 or 2 to send, or sends NAK. Waits for the host's ACK and reports it |
| 1 | Holds the staged endpoint 0 reply (descriptors, status) |
| 2 | Holds the staged endpoint 1 reply (key reports) |
| 3 | Sees a bus reset: SE0 much longer than an end of packet |

Both lanes use the same two pins. The crossbar drives them only while lane 0 sends, using the lane's output enable. That is what a real device does on its D+ and D- wires.

**Why not one engine?** The reply must start within 4.3 us, but the MCU needs about 13 us to move one word over SPI. Engines 1 and 2 hold the reply in their FIFOs, so engine 0 only has to say "go".

**Why an interrupt, and why at the token?** The MCU sleeps until the chip's `HOST_IRQ` pin goes high. Engine 0 raises it at each SETUP or OUT token and with each IN report; engine 3 raises it on a bus reset. The first version raised it at the end of the data packet instead. By the time the MCU woke and read, engine 0's 2-word RX FIFO was full, engine 0 stalled on its push, and the host's next IN went unanswered three times. Raised at the token, the MCU reads the data words while they arrive. Polling also works, but keeps the SPI bus busy all the time: 63 frames per ms against 43 in the enumeration test.

**Why the NAK guard flags?** After a SETUP or a bus reset, any reply staged before it is stale. Engine 0 NAKs every IN until the MCU has caught up and clears the flag. Without this, a stale descriptor could go out as the answer to a new request.

## How it is checked

Each check uses a judge we did not write, or one that shares no code with the chip:

- **Our host controller** (`usbsim/hostctl.py`) enumerates the chip through its pins in cocotb. Its packet code (`usbsim/link.py`) shares nothing with the lanes.
- **sigrok's USB decoders** read every change of the two wires during that run: 245 packets with no CRC or framing errors.
- **The turnaround** is measured on every reply: 3.05 to 4.08 bit times, against the 6.5 limit.
- **Checks that must fail:** a SETUP with a bad CRC16 gets no ACK; a reply the host does not ACK is sent again with the same data toggle; host and chip never drive the pair at the same time.
- **Linux:** a Linux 6.8 kernel in QEMU enumerates the chip RTL through QEMU's usbredir device and our bridge, binds `usbhid`, and reads the line the chip types.

## Linux and a slow simulation

The simulated chip runs about 30 s of wall time per ms of bus time. Linux gives up on a control request after 5 s. So the bridge stops the guest's clocks (QEMU's `stop` command) while the simulation answers, and starts them again afterwards (`cont`). The guest sees a device that answers at once.

Two runs show this matters. With the reference keyboard slowed to 8 s per request and the guest paused, Linux enumerates it and reads the typed line. Without the pause, Linux reports no device.

The simulation also stops between requests: it blocks on the socket, so its clock does not run while the bridge thinks. A reply that follows a request is therefore never missed.

The bridge pauses the guest during interrupt polls too, so the guest's clocks move only by the poll interval between polls. That exposed a detail of Linux worth knowing: `usbhid` drops reports for 50 ms after it opens a device. At full speed that never matters. With the guest's time crawling, the first keys fell inside that window and vanished. The same loss shows with the fast reference keyboard slowed to 1.4 s per poll, so it is a timing effect, not the chip. The fix is to count the typing delay in guest time.

**Why this counts as evidence.** Every request Linux makes goes to the chip RTL: QEMU's probe, SeaBIOS, then the kernel's enumeration, about 1,800 bus requests in all (1,807 in the logged run). Nothing on the Linux side knows the device is simulated.

## What to concede if asked

- **The MCU does the request logic.** The chip handles the bus and the timing, not the meaning of each request. With `LD` (ISA v1.4) the descriptors fit in program memory and the chip could answer them itself.
- **Two shortcuts.** The firmware checks neither the token CRC5 nor the device address, because there is one device on the bus. A CRC5 preset in v1.4 would fix the first.
- **Missed tokens.** Engine 0's RX FIFO holds 2 words, and a SETUP record is 4. While the MCU drains it, a token can go unanswered. The host then times out and asks again, as it does after any lost packet.
- **Simulation only.** All of this runs on the RTL. Gate level needs the netlist and cell models, and hardware needs a board.
