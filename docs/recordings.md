# Recordings of Real Devices

No real sensor, card or charger has ever been connected to Chameleon, because there is no chip yet. The one real part it has met is a flash memory on [FPGA boards](../fpga/acorn/README.md#the-first-real-part). But other people have connected theirs to a logic analyzer. The [sigrok project](https://sigrok.org/wiki/Example_dumps) collects such recordings, and they are in the public domain. This page plays them into the chip.

Every edge of a recording goes to a pin of the simulated chip, at its real speed for all but [two programs](#what-this-does-not-show). The chip's program for that protocol listens, and the host reads what it heard over SPI. sigrok's decoder reads the same recording, and a script compares the two lists. Five of them [play in your browser](https://vigneshnagarajan.me/Chameleon-ASIC/#devices). All of them were also played into the chip on [five real FPGA boards](../fpga/acorn/README.md), and its pins did the same there on every clock.

A tester who writes both sides of a bus from one standard gets two sides that fit. A real device does not care about my tests. Six programs failed here that had passed all of them ([what was wrong](#six-programs-failed)). The short version is in [explainer 27](explainers/27-recordings-of-real-devices.md).

## Results

<!-- table -->
| Program | Recorded from | Recordings | Length | Messages in sigrok | The same from the chip |
|---|---|---|---|---|---|
| [cec](../programs/cec/README.md) | a Sony TV with a Yamaha and a Denon amplifier | 5 | 17.4 s | 196 | 196 |
| [usb_power_delivery](../programs/usb_power_delivery/README.md) | chargers with a MacBook, a Chromebook Pixel, a ThinkPad and a sink module | 9 | 0.8 s | 291 | 285 |
| [qi](../programs/qi/README.md) | two wireless charging receivers | 2 | 8.1 s | 42 | 42 |
| [can](../programs/can/README.md) | a Microchip demo board, and a boat: GPS and fuel flow on NMEA 2000 | 8 | 0.6 s | 441 | 327 |
| [sae_j1850_vpw](../programs/sae_j1850_vpw/README.md) | a General Motors engine computer | 1 | 0.7 s | 191 | 38 |
| [dmx512](../programs/dmx512/README.md) | stage lighting desks of five makers | 17 | 2.1 s | 32,031 | 23,525 |
| [dali](../programs/dali/README.md) | a Rako lighting controller with its ballasts | 1 | 0.4 s | 9 | 9 |
| [dsi](../programs/dsi/README.md) | a Rako dimmer | 1 | 1.0 s | 39 | 39 |
| [em4100](../programs/em4100/README.md) | cards and key fobs. The file name has the number | 16 | 6.4 s | 170 | 170 |
| [wiegand](../programs/wiegand/README.md) | a card reader | 1 | 0.3 s | 2 | 2 |
| [miller](../programs/miller/README.md) | an MFRC522 card reader | 1 | 0.0 s | 2 | 2 |
| [dcf77](../programs/dcf77/README.md) | the time signal of Germany, off the air | 6 | 50 min | 34 | 15 |
| [ir_nec](../programs/ir_nec/README.md) | three remote controls | 10 | 9.2 s | 185 | 185 |
| [ir_rc5](../programs/ir_rc5/README.md) | a remote control | 4 | 2.5 s | 55 | 55 |
| [ir_rc6](../programs/ir_rc6/README.md) | three remote controls | 3 | 3.6 s | 74 | 74 |
| [ir_sirc](../programs/ir_sirc/README.md) | Sony remote controls | 2 | 0.3 s | 6 | 5 |
| [am230x](../programs/am230x/README.md) | eight types of humidity sensor | 26 | 0.9 s | 78 | 78 |
| [ook_oregon](../programs/ook_oregon/README.md) | four weather sensors | 4 | 0.6 s | 4 | 4 |
| [uart](../programs/uart_rx/README.md) | multimeters, a scale, a GPS receiver, a music keyboard, Bluetooth modules, an e-book reader, a display and Modbus devices | 151 | 14.1 s | 8,926 | 8,919 |
| [usb_ls](../programs/usb_ls/README.md) | a Logitech mouse | 9 | 1.6 s | 411 | 399 |
| [pjdl](../programs/pjdl/README.md) | two microcontroller boards | 2 | 0.8 s | 45 | 45 |
| [caliper](../programs/caliper/README.md) | a digital caliper. The file name has the length | 14 | 4.1 s | 194 | 194 |
| [signature](../programs/signature/README.md) | a Hewlett-Packard instrument. The file name has the signature of its service manual | 4 | 0.8 s | 4 | 4 |
| [rc_encode](../programs/rc_encode/README.md) | a remote control for mains sockets | 3 | 1.5 s | 36 | 29 |
| [stepper_motor](../programs/stepper_motor/README.md) | two axes of a machine with stepper motors | 1 | 0.1 s | 1,476 | 1,476 |
| [xy2_100](../programs/xy2_100/README.md) | a laser scanner controller | 2 | 0.0 s | 2 | 2 |
| [flexray](../programs/flexray/README.md) | a FlexRay evaluation board | 4 | 0.1 s | 39 | 37 |
| [i2c_target](../programs/i2c_target/README.md) | the controllers of many boards. The chip answers in place of the memory, clock or sensor | 103 | 8.6 s | 4,881 | 4,462 |
| [mdio](../programs/mdio/README.md) | the station that asks a LAN8720A network transceiver. The chip answers in its place | 3 | 0.0 s | 67 | 67 |
| [spi_target](../programs/spi_target/README.md) | two microcontrollers, one with a display driver and one with a synthesizer. The chip answers in place of the device | 2 | 0.0 s | 82 | 82 |
| [i2s](../programs/i2s/README.md) | an audio stream | 1 | 0.2 s | 3,198 | 3,198 |
| **31 programs** | | **416** | **52 min** | **53,211** | **43,965** |

**sigrok hears a message in 407 of the 416. In 373 of these the chip hears every one that sigrok hears.** In 352 the two lists are the same, and in the other 21 the chip hears more.
<!-- end -->

In the table, "the same" counts messages that agree in content and order. A message is whatever the protocol has: a byte, a frame, a key press, a measurement.

```bash
python3 test/recordings/run.py --short     # one recording of each protocol, 3 minutes
python3 test/recordings/run.py             # all of them, about 35 minutes on 5 cores
```

The first run downloads the recordings, about 80 MB. All of them also run in [CI](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/recordings.yaml), against the counts in [results.json](../test/recordings/results.json).

## The Chip in Place of the Device

A recording cannot answer. So for three of the buses, the chip takes the place of the device. Everything that the device did is taken off the wire, and only the other side is left: a laptop that asks a monitor what it can show, or a board that sets up its network transceiver. The chip has to send every acknowledge and every answer itself, at the right moment. sigrok then reads the pins, and the conversation has to be the one of the recording.

As a control, the same run with the chip switched off gives no message that is right, except for writes that need no answer.

## Six Programs Failed

| Program | Before | Now | What the real device did |
|---|---|---|---|
| [usb_power_delivery](../programs/usb_power_delivery/README.md) | 215 of 291 messages | 285 | The first half bit of a packet is up to 0.7 us too long. The clock recovery then stayed on the wrong half of every bit, to the end of the packet |
| [qi](../programs/qi/README.md) | 14 of 42 packets | 42 | Some packets begin without their first edge. The half bits of one sender last 348 us, where 250 us is normal |
| [dmx512](../programs/dmx512/README.md) | 256 of 1,845 bytes from one lighting desk | 1,845 | Its pause after a break is 4 us long. That was right in 1986, and since 1990 the standard asks for 8 us |
| [signature](../programs/signature/README.md) | 0 of 4 signatures | 4 | One wire is both START and STOP. HP's own note allows that |
| [ook](../programs/ook/README.md) | 0 of 1 packet from one weather sensor | 1 | Its receiver makes the on times shorter than the off times. The program read each bit too close to its edge |
| [i2c_target](../programs/i2c_target/README.md) | 58 of 282 transfers of one USB thermometer | 282 | Its controller acknowledges the last byte of a read too, and then sends STOP. The standard asks for no acknowledge there. The program waited for a clock that never came, and held the bus |

All six are fixed in the program. The chip did not change. Each has a new test that fails with the old program (FV-76 to FV-81 in [firmware-verification.md](firmware-verification.md)). The memory program [eeprom24xx](../programs/eeprom24xx/README.md) shares the code of the last one. It had the same fault and is fixed too.

The first one comes from a rule of the hardware. A lane ignores an edge that is more than a quarter of a period away from the expected place, unless the line was quiet before. That protects it from spikes. After a long first bit every later edge is far away, so it never recovers. The program now sets the quiet time to two half bits, and the first bit without an edge in its middle puts the lane right.

## With Edges That Are a Little Off

A receiver can read a recording and still be close to missing it. So [bent.py](../test/recordings/bent.py) moves the edges of 30 recordings of 20 programs, and counts how many of the original messages the chip and sigrok still find:

<!-- bent -->
| Change | Messages | Read by the chip | Read by sigrok | Programs that lose one |
|---|---|---|---|---|
| The sender is 2% fast | 1151 | 1151 | 1144 |  |
| The sender is 2% slow | 1151 | 1151 | 1151 |  |
| Every rising edge comes late by 0.15 of the shortest pulse | 1151 | 1151 | 1147 |  |
| Every falling edge comes late by 0.15 | 1151 | 1151 | 1141 |  |
| Every edge moves by up to 0.1, at random | 1151 | 1148 | 1140 | usb_power_delivery |
| The first edge after a pause comes late by 0.2 | 1151 | 1151 | 1151 |  |
| The first edge after a pause comes early by 0.2 | 1151 | 1151 | 1151 |  |
<!-- end of bent -->

The first run found two receivers with less margin than they should have. Both are fixed, and the table is from after that (FV-82, FV-83). [ir_nec](../programs/ir_nec/README.md) looked at each pulse later than its own comments say. [em4100](../programs/em4100/README.md) looked at 62% of a bit instead of 75%, and a real card reader makes levels that last almost that long.

## Where the Lists Differ

| Program | What is missing or different | Why |
|---|---|---|
| dmx512 | 8,506 bytes from one adapter | Its break is 50 to 55 us long, and the standard asks for 88. The chip waits for a break of 88 us |
| can | 57 of 110 frames in each of the two recordings on the boat | They have two samples in a bit, so an edge can be half a bit off |
| sae_j1850_vpw | 153 of 191 messages | The recording is full of spikes, which the input filter of the chip is too short to remove. And the probe makes every active pulse 32 us longer, so 64 us become 96, which the standard already calls a long one. With the spikes under 2 us removed and the 32 us taken off, the chip reads all 191. sigrok reads the recording as it is |
| usb_power_delivery | 6 of 291 messages | In four of them the half bits are up to 40 % too short or too long |
| usb_ls | 12 of 411 packets, each an acknowledge | It comes 6 us after a data packet, when the queue to the host is still full. The [README](../programs/usb_ls/README.md) has this limit |
| dcf77 | 19 of 34 minutes | Mostly sigrok. The recordings are from January 9 and 10, 2012. The chip gives 20 minutes with such a date, and sigrok 15. Reception is bad in the rest, and there the chip has 4 wrong minutes too. A host should check the parity bits |
| rc_encode | 7 of 32 codes in one recording | Somebody let go of the button, and the pulses run down. sigrok marks bits as unclear. The chip reads the same code all 7 times |
| i2c_target | 414 of 4,881 transfers, in nine recordings of five devices | The real device was busy and did not acknowledge. The program is never busy. It acknowledges, and the conversation goes another way |
| i2c_target | 5 transfers in two other recordings | They have one or two samples in half a clock, so clock and data change at the same moment |
| em4100 | Nothing missing, 11 more | The recording stops just before the last card reading ends. sigrok waits for the edge that never comes |
| am230x | Nothing missing, 26 more | The request was shorter than sigrok wants, and the sensor answered anyway |
| uart | 7 of 8,926 bytes | Three have only three samples in a bit. The rest are cut off by the end of a recording |

A recording often starts or ends in the middle of a message. That explains single messages more or less in the other rows.

## What This Does Not Show

- **It is still a simulation.** The pins get clean edges at the times of the recording. A real wire also has slow edges and noise.
- **A recording does not react.** Even where the chip answers, the other side goes on as it did on that day.
- **The recordings are prepared a little.** Long pauses are shortened. Long recordings are often cut to their first 0.2 to 1.5 seconds. In the recordings of USB Power Delivery the acknowledges of the real device are taken out, because the chip sends its own.
- **The chip also reported 83 damaged messages.** 33 of them are in the recording with the spikes, 34 are bytes of serial lines. They count as not heard, and not as something extra.
- **The judge is sigrok.** For some protocols its authors wrote the decoder with the same recordings at hand.
- **Many recordings are left out.** The collection has more protocols than this. A recording also stays out if it has too few samples in a bit, is longer than a few seconds on a slow protocol, or has a format that the program does not take, such as a serial line with parity.
- **Maple bus is not here.** In the recordings of a Dreamcast, the data change 100 to 250 ns after the clock. The [program](../programs/maple_bus/README.md) needs 150 ns.
- **Two run at another speed.** The time signal is 1,000 times faster than life, because one message takes a minute. The signatures are at 80 % of their speed, because the recording makes some clocks 17 % too short.
