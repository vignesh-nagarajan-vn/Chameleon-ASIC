# usb_power_delivery

USB Power Delivery on one CC line (BMC, 300 kbit/s), source and sink. Sealed list #34; decoder `usb_power_delivery`.

One program, `usb_pd.cham`, is a port. It sends messages, receives messages and answers each good SOP message with GoodCRC by itself, except a GoodCRC. Source or sink is a matter of the headers and objects the host writes.

How it works: BMC is NRZI at the half-bit rate, so lane 0 sends and receives half bits with its NRZI codec and clock recovery. The engine does the preamble, the ordered sets, 4b5b and the message structure. Lane 1 has no pin. It computes the CRC-32 and returns it to the engine in loop mode.

Pins and configuration: the CC line is a bidirectional pin routed to `line_p` of lane 0, with the lane's `oe` as output enable. The same pin is the input of lane 0. Engine `DIV` is 1.0, `OUT_RIGHT = 1`, `IN_RIGHT = 1`.

| Lane register | Lane 0 | Lane 1 |
|---|---|---|
| `LDIV` | 100.0 clocks (half a bit) | 4.0 |
| `CTRL` | `IDLE_BITS` 2 (3.3 us) | CRC width 32 |
| `SYNC` | `0x4444`, 16 bits (preamble) | 0, 1 bit |
| CRC preset A | not used | CRC-32 |

`IDLE_BITS` has to be 2. Real ports stretch the first half bit of a packet by up to 0.7 us. The lane ignores edges that are more than a quarter of a half bit off, unless the line has been quiet for `IDLE_BITS`. With 2 it finds the right phase again after the first full bit without an edge in the middle. The word `gap` in the program holds the rest of the quiet time before the port sends, 340 ticks of 67 ns at 300 kbit/s. At another rate the host scales it.

Messages lie in the shared memory: the 16-bit header in the first word, then up to 7 data objects.

Host word in: bits 9:0 address of the message, bits 31:12 the ordered set as four symbol codes of 5 bits, first one lowest (17 Sync-1, 18 Sync-2, 19 Sync-3, 20 RST-1, 21 RST-2). SOP is `0x94631000`. Address 0 sends the ordered set alone, for a hard reset. The word `goodcrc` in the program is the header of the chip's GoodCRC. The host sets its role and revision bits.

Host word out, one per packet: bits 9:0 address of the message in one of four buffers from `0x3C0`, bits 31:12 the ordered set, bits 11:10 the status.

| Status | Meaning |
|---|---|
| 0 | Good message |
| 1 | Hard reset or cable reset |
| 2 | Bad symbol, bad CRC or missing EOP |

An edge ends the last bit of a packet. If it goes up, the line stays high for one more bit, as section 5.8.1 of the specification asks. Then it is low for two half bits and released.

The port hears a packet that starts 8 us after the last one, and starts its own after 26 us of quiet. The standard asks for 25 us. SOP is accepted with three of its four symbols right. One case is missed: a first symbol so damaged that it begins with 0, 1 looks like more preamble. SOP' and SOP'' messages are reported but not answered. If the RX FIFO is full, the message is dropped without GoodCRC, so the sender tries again.

Tested: at four times 300 kbit/s, the chip as sink receives capabilities, answers GoodCRC, sends a request, and receives GoodCRC and Accept from a partner 5% fast or slow. At the real 300 kbit/s, the chip as source sends capabilities with a hard reset queued behind them. The test checks every edge of the chip, the preamble, the CRC, the inter-frame gap, the GoodCRC delay, the final low level and the release of the line. sigrok's `usb_power_delivery` checks ordered set, header, objects, CRC and EOP. Negative controls: a wrong CRC, an illegal symbol, a packet that breaks off, and a flipped bit in the chip's own packet. All in [test_usb_power_delivery_chip.py](../../test/test_usb_power_delivery_chip.py). A run outside the chip test covered 0 to 7 objects in both directions and a partner 10% fast and slow, at four times the rate.

Tested a second time by a session that had not read the program, in [test_cross_usb_pd_chip.py](../../test/test_cross_usb_pd_chip.py): partners 10% off, SOP' and SOP'', damaged and cut packets, and the shortest gaps. It found that a message 25 us after a GoodCRC was not heard (FV-24, fixed).

It was tested a third time when the specification was opened. After a packet whose last edge goes up the line was high for only half a bit (FV-60, fixed, `cross_usb_pd_end_of_frame`).

Nine recordings of real chargers and adapters were played into the port ([recordings](../../docs/recordings.md)). It missed a quarter of their messages, because their first half bit is too long (FV-76, fixed, `cross_usb_pd_long_first_bit`).

ISA features used: NRZI codec with DPLL and sync on lane 0, CRC in loop mode on lane 1, `ld` tables for 4b5b, messages in memory, `jmp lane` polling.

Limits: digital only. A hard reset waits behind queued messages, and section 5.6.4 has it interrupt them. Status 1 comes with two RST-1 symbols or more. The specification takes a reset with three of its four symbols right, so the host must compare the ordered set. After a packet that the port could not read it starts 26 us after the last edge, where 5.8.5.4 has it find the line idle first and then wait 25 us. The CC line needs an outside driver and receiver for its 1.125 V swing, and Rp or Rd for attach detection. Retries, timers and the policy engine are host software. Extended messages longer than 7 objects are not supported. The host sees no error for a packet with an unreadable preamble. After a packet that is cut off, the port needs up to 0.1 ms of quiet before it hears the next one. The program uses both lanes.

Source: [USB Power Delivery Specification R3.0, V1.1](https://community.infineon.com/gfawx74859/attachments/gfawx74859/USBHostsHubsTransceivers/1387/1/USB_PD_R3_0%20V1.1%2020170112.pdf), sections 5.3 to 5.8 (4b5b, ordered sets, CRC, resets, BMC, timing) and 6.6.1 (GoodCRC within 195 us). Opened and compared with the program and the tests on 2026-12-26. It showed one fault, FV-60. Later revisions were not opened. The program was first written from general knowledge.

**What the host has to do, and by when.** The four buffers are used in turn, also for a repeated, a bad or a dropped packet, and the program does not look if a message was read. So the host has to copy a message out of the memory before the fourth packet after it. If the next packets are as short as a GoodCRC (149 bits) and follow after 25 us, that is about 1.9 ms after its report. If the host is late, it reads the words of a later message, or of two messages, and the report still says status 0. This also happens while two reports wait in the FIFO: the sender then repeats a third message, and each try takes the next buffer. Found by [formal/ontime](../../formal/ontime/README.md#what-it-found).
