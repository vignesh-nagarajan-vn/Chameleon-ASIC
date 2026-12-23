# usb_power_delivery

USB Power Delivery on one CC line (BMC, 300 kbit/s), source and sink. Sealed list #34; decoder `usb_power_delivery`.

One program, `usb_pd.cham`, is a port. It sends messages, receives messages and answers each good SOP message with GoodCRC by itself. Source or sink is a matter of the headers and objects the host writes.

How it works: BMC is NRZI at the half-bit rate, so lane 0 sends and receives half bits with its NRZI codec and clock recovery. The engine does the preamble, the ordered sets, 4b5b and the message structure. Lane 1 has no pin. It computes the CRC-32 and returns it to the engine in loop mode.

Pins and configuration: the CC line is a bidirectional pin routed to `line_p` of lane 0, with the lane's `oe` as output enable. The same pin is the input of lane 0. Engine `DIV` is 1.0, `OUT_RIGHT = 1`, `IN_RIGHT = 1`.

| Lane register | Lane 0 | Lane 1 |
|---|---|---|
| `LDIV` | 100.0 clocks (half a bit) | 4.0 |
| `CTRL` | `IDLE_BITS` 12 (20 us, less than the inter-frame gap of 25 us) | CRC width 32 |
| `SYNC` | `0x4444`, 16 bits (preamble) | 0, 1 bit |
| CRC preset A | not used | CRC-32 |

Messages lie in the shared memory: the 16-bit header in the first word, then up to 7 data objects.

Host word in: bits 9:0 address of the message, bits 31:12 the ordered set as four symbol codes of 5 bits, first one lowest (17 Sync-1, 18 Sync-2, 19 Sync-3, 20 RST-1, 21 RST-2). SOP is `0x94631000`. Address 0 sends the ordered set alone, for a hard reset. The word `goodcrc` in the program is the header of the chip's GoodCRC. The host sets its role and revision bits.

Host word out, one per packet: bits 9:0 address of the message in one of four buffers from `0x3C0`, bits 31:12 the ordered set, bits 11:10 the status.

| Status | Meaning |
|---|---|
| 0 | Good message |
| 1 | Hard reset or cable reset |
| 2 | Bad symbol, bad CRC or missing EOP |

The port hears a packet that starts 20 us after the last one, and starts its own after 26 us of quiet. The standard asks for 25 us. SOP is accepted with three of its four symbols right. One case is missed: a first symbol so damaged that it begins with 0, 1 looks like more preamble. SOP' and SOP'' messages are reported but not answered. If the RX FIFO is full, the message is dropped without GoodCRC, so the sender tries again.

Tested: at four times 300 kbit/s, the chip as sink receives capabilities, answers GoodCRC, sends a request, and receives GoodCRC and Accept from a partner 5% fast or slow. At the real 300 kbit/s, the chip as source sends capabilities with a hard reset queued behind them. The test checks every edge of the chip, the preamble, the CRC, the inter-frame gap, the GoodCRC delay, the final low level and the release of the line. sigrok's `usb_power_delivery` checks ordered set, header, objects, CRC and EOP. Negative controls: a wrong CRC, an illegal symbol, a packet that breaks off, and a flipped bit in the chip's own packet. All in [test_usb_power_delivery_chip.py](../../test/test_usb_power_delivery_chip.py). A run outside the chip test covered 0 to 7 objects in both directions and a partner 10% fast and slow, at four times the rate.

Tested a second time by a session that had not read the program, in [test_cross_usb_pd_chip.py](../../test/test_cross_usb_pd_chip.py): partners 10% off, SOP' and SOP'', damaged and cut packets, and the shortest gaps. It found that a message 25 us after a GoodCRC was not heard (FV-24, fixed).

ISA features used: NRZI codec with DPLL and sync on lane 0, CRC in loop mode on lane 1, `ld` tables for 4b5b, messages in memory, `jmp lane` polling.

Limits: digital only. The CC line needs an outside driver and receiver for its 1.125 V swing, and Rp or Rd for attach detection. Retries, timers and the policy engine are host software. Extended messages longer than 7 objects are not supported. The host sees no error for a packet with an unreadable preamble. After a packet that is cut off, the port needs up to 0.1 ms of quiet before it hears the next one. The program uses both lanes.

Source: general knowledge of the USB PD physical layer (BMC, 4b5b, ordered sets, CRC, timing limits). The specification was not opened in this session. The sigrok decoder was read for its options and output format. It holds the same 4b5b table.
