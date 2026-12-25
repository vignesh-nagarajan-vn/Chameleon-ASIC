# Public Draw

A second round of protocols on the frozen chip. A public random beacon draws the order, so nobody could choose or predict it.

[Round one](../prereg.md) sealed its list by hash and passed 37 of 37. It has a known weakness: part of the hardware was built after the list was hashed, and the plaintext was on the owner's machine. This round has no such gap. The hardware has been frozen since 2026-12-22 (tag `rtl-freeze-2`), and the number that decides the order did not exist when these rules were pushed.

Sections 1 to 5 were written before the draw. Section 6 on came after it.

## 1. Pool

The source is the same catalogue as in round one: the 130 decoders of `pysigrok-libsigrokdecode` 0.0.2, with the classes in [prereg/list.txt](../prereg/list.txt). The pool is what round one left out and what has no program yet: the classes `X-STACK` (59), `X-RATE` (7), `X-PINS` (3), `X-SAMEBITS` (1), `X-UMBRELLA` (1) and `X-NOPROTO` (13), 84 decoders in all.

[pool.txt](pool.txt) lists each of them. **75 are in, 9 are out.** A decoder is out only if there is nothing to emulate, if it has a program already, or if the chip physically cannot do it. The limits for the last case are 19 protocol pins (5 inputs, 6 outputs, 8 both ways) and a 60 MHz clock. No decoder was left out for that last reason. The reason for each of the 9 is in the file: 8 are tools that measure, filter or display, and 1 has a program.

These are in although they are doubtful, because the rule is to keep a doubtful one:

- `z80` and `ieee488` have more lines in full than the chip has pins. All lines that their decoders need fit.
- `ac97`, `lfast`, `sipi` and `lpc` have nominal rates near or above what an engine reaches.
- `ir_irmp` needs a native library that is not in the Python package. It covers many protocols. If it comes up, the first one in the library's list that has no program in this repository is taken.

## 2. Draw

- **Beacon:** drand quicknet, chain `52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971`. One round every 3 seconds, genesis at Unix time 1692803367 (source: `https://api.drand.sh/<chain>/info`, read on 2026-12-25).
- **Round: 35139932**, due on 2026-12-25 at 18:26:00 UTC.
- **Order:** ascending SHA-256 of the UTF-8 string `randomness + sigrok id`. The randomness is the 64 lower-case hex digits that the beacon prints.
- [draw.py](draw.py) derives the order. `python docs/draw/draw.py --check` does it again from the saved round.
- The workflow [public draw](../../.github/workflows/draw_beacon.yaml) starts with the push of these rules. It logs that the round does not exist, waits for it, reads it on GitHub's servers and prints the order.

No program for any protocol of the pool is written before the draw. The time until then goes into the test bench and the scoring script.

## 3. Pass Rules

A protocol passes when all of these hold:

1. **Program.** `programs/<sigrok id>/` has a README. It has a `.cham` program, or the README names the program of the library that is used, unchanged, and says which host words are new.
2. **Chip test.** `test/test_<sigrok id>_chip.py` drives the chip only through its pins. Every test in it passes at RTL and at gate level on the netlist of the frozen commit. No test may be skipped.
3. **Outside decoder.** The sigrok decoder with that id reads seeded random payloads back from the recorded pins, and the test compares the values.
4. **Negative control.** A test whose name ends in `_negative` corrupts the data or the waveform, and the check must refuse it.
5. **No hardware change.** `git diff rtl-freeze-2 -- hw src` is empty.

**Rates.** Round one ran slow protocols faster than life, because a simulated millisecond costs seconds. That stays allowed and is stated. The other direction is new in this pool. If a document gives a lowest rate and the test runs below it, the protocol does not count as passed. It gets its own result, **reduced rate**, with the factor, and its own count.

**Failed** needs a reason: a limit of the chip, or a decoder bug shown against the document. Lack of time is **unfinished**. Nothing leaves the list.

## 4. Counting

Every protocol has a group in [pool.txt](pool.txt), fixed before the draw. The group follows from the round-one class and from nothing else.

| Group | Meaning | Classes | In the pool |
|---|---|---|---|
| a | New pin-level framing | `X-RATE`, `X-PINS`, `X-UMBRELLA`, `X-NOPROTO` | 19 |
| b | A message format or a device command set on a link that has a program | `X-STACK`, `X-SAMEBITS` | 56 |

- **The two groups are never added into one number without saying so.** Group b is mostly host words on a link program. It says that the chip is useful with real parts. It says little about new framing.
- 8 of the 19 in group a are `X-NOPROTO`: a line code, a pulse or the state of parallel lines. The result line gives their number too.
- Neither group is added to the 37 of round one.

## 5. Scoring

- The workflow `draw` runs the tests of a protocol at both levels. [draw_score.py](../../scripts/draw_score.py) reads the results from GitHub and writes the table. Nobody types a result. [notes.json](notes.json) holds only the roles, the documents, the reasons for a failure and the factor of a reduced rate.
- **The first scored run is kept.** It is the first finished run of the workflow `draw` that has a result for the protocol at both levels. The table shows it next to the present result, also if the protocol is fixed later. Tests that the author runs before that, on their own machine, are not recorded.
- A result counts only while the test, the program and the shared bench are the ones it ran on. After a change the protocol is unfinished until it has run again.
- Protocols are attempted strictly in drawn order. One that takes more than about 20 minutes is recorded as unfinished and the next one is started.
- After the build, every passed protocol is attacked: new seeds, two frames queued back to back, and a sender clock 1 % fast and slow where the protocol has a receiver. Every fault goes into this page, fixed or not.

## 6. Results

<!-- draw_score.py: begin -->
- **Group a, new pin-level framing:** 0 passed, 0 at a reduced rate, 0 failed, 15 unfinished, 4 not started, of 19 in the pool. In their first scored run 0 of 0 had all tests green. Of the 0 passed, 0 are `X-NOPROTO` (a line code, a pulse or the state of parallel lines).
- **Group b, message formats and device commands:** 0 passed, 0 at a reduced rate, 1 failed, 31 unfinished, 24 not started, of 56 in the pool. In their first scored run 0 of 0 had all tests green.

Written by [draw_score.py](../../scripts/draw_score.py) from the runs of the workflow `draw`. RTL and gates: tests passed in the newest scored run.

| # | Protocol | Group | Roles built | Document | First scored run | RTL | Gates | Result |
|---|---|---|---|---|---|---|---|---|
| 1 | [amulet_ascii](../../programs/amulet_ascii), Amulet LCD ASCII | b | host processor, display | not open |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 2 | [eeprom24xx](../../programs/eeprom24xx), 24xx I²C EEPROM | b | memory, controller | Microchip 24AA02 and 24LC64 data sheets, open |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 3 | [stepper_motor](../../programs/stepper_motor), Stepper motor position / speed | a | controller, driver side | TI DRV8825 data sheet (open), Allegro A4988 (not opened) |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 4 | [onewire_network](../../programs/onewire_network), 1-Wire serial communication bus (network layer) | b | controller, device | Maxim application notes 126 and 187, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 5 | [seven_segment](../../programs/seven_segment), 7-segment display | a | display driver, reader | no standard; common segment names |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 6 | [maple_bus](../../programs/maple_bus), SEGA Maple bus | a | controller, peripheral | public notes by M. Comstedt, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 7 | [mcs48](../../programs/mcs48), Intel MCS-48 | a | program memory, CPU | Intel MCS-48 user's manual, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 8 | [parallel](../../programs/parallel), Parallel sync bus | a | sender, receiver | no standard |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 9 | [jtag_stm32](../../programs/jtag_stm32), Joint Test Action Group / ST STM32 | b | debugger | ARM IHI 0031 and ST RM0008, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 10 | [pan1321](../../programs/pan1321), Panasonic PAN1321 | b | host, module | PAN1321 AT command manual, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 11 | [ds28ea00](../../programs/ds28ea00), Maxim DS28EA00 1-Wire digital thermometer | b | controller, thermometer | Maxim DS28EA00 data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 12 | [rgb_led_spi](../../programs/rgb_led_spi), RGB LED string decoder (SPI) | b | controller, LED driver | Worldsemi WS2801 data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 13 | [spiflash](../../programs/spiflash), SPI flash/EEPROM chips | b | controller, flash | Winbond W25Q80DV data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 14 | [enc28j60](../../programs/enc28j60), Microchip ENC28J60 | b | host | Microchip DS39662, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 15 | [miller](../../programs/miller), Miller encoding | a | reader, card | ISO/IEC 14443-2, not open |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 16 | [avr_isp](../../programs/avr_isp), AVR In-System Programming | b | programmer | Atmel ATmega168 data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 17 | [lfast](../../programs/lfast), NXP LFAST interface | a | sender, receiver | NXP and Infineon manuals (LFAST, HSCT), not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 18 | [x2444m](../../programs/x2444m), Xicor X2444M/P | b | controller | Xicor X2444 data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 19 | [hdcp](../../programs/hdcp), HDCP over HDMI | b | source, sink | HDCP 1.4 and 2.2 specifications, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 20 | [sbus_futaba](../../programs/sbus_futaba), Futaba SBUS (Serial bus) | b | sender, receiver | no public document |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 21 | [nes_gamepad](../../programs/nes_gamepad), Nintendo Entertainment System gamepad | b | console, gamepad | no public document |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 22 | [adns5020](../../programs/adns5020), Avago ADNS-5020 | b | controller | Avago ADNS-5020-EN data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 23 | [cc1101](../../programs/cc1101), Texas Instruments CC1101 | b | controller | TI CC1101 data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 24 | [sipi](../../programs/sipi), NXP SIPI interface | b | both ends | Infineon TC27x manual (HSSL), not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 25 | [ook](../../programs/ook), On-off keying | a | sender, receiver | no standard |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 26 | [mlx90614](../../programs/mlx90614), Melexis MLX90614 | b | controller | SMBus 2.0 and Melexis MLX90614 data sheet, not opened |  |  |  | failed: The decoder shows nothing for a correct SMBus read word: after the repeated start it waits for the address with the write bit. The second test shows it. |
| 27 | [ook_oregon](../../programs/ook_oregon), Oregon Scientific | b | sensor, station | no public document; amateur notes |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 28 | [mxc6225xu](../../programs/mxc6225xu), MEMSIC MXC6225XU | b | controller | MEMSIC MXC6225XU data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 29 | [rfm12](../../programs/rfm12), HopeRF RFM12 | b | controller | HopeRF RFM12B data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 30 | [signature](../../programs/signature), Signature analysis | a | analyser, source | HP Application Note 222, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 31 | [st25r39xx_spi](../../programs/st25r39xx_spi), STMicroelectronics ST25R39xx | b | controller | ST ST25R3916 data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 32 | [spdif](../../programs/spdif), Sony/Philips Digital Interface Format | a | sender, receiver | IEC 60958-1, not open |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 33 | [cfp](../../programs/cfp), 100 Gigabit C form-factor pluggable | b | station | CFP MSA Management Interface Specification, not opened |  |  |  | unfinished, missing: program, scored run of this version, all tests passed, negative control |
| 34 | [arm_tpiu](../../programs/arm_tpiu), ARM Trace Port Interface Unit | b | target, probe | ARM IHI 0029, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 35 | [usb_request](../../programs/usb_request), Universal Serial Bus (LS/FS) transaction/request | b | host | USB 2.0 specification, not opened |  |  |  | unfinished, missing: drawn decoder, scored run of this version, all tests passed, negative control |
| 36 | [ds243x](../../programs/ds243x), Maxim DS2432/3 | b | host | DS2432 data sheet, not opened |  |  |  | unfinished, missing: program, scored run of this version, all tests passed, negative control |
| 37 | [ir_irmp](../../programs/ir_irmp), IR IRMP | a |  |  |  |  |  | unfinished, missing: program, chip test, drawn decoder, scored run of this version, all tests passed, negative control (the decoder needs the native IRMP library, which is not in the Python package) |
| 38 | [flexray](../../programs/flexray), FlexRay | a | sender, receiver | FlexRay 3.0.1 and ISO 17458-2, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 39 | [nrf24l01](../../programs/nrf24l01), Nordic Semiconductor nRF24L01(+) | b | host | nRF24L01+ product specification, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 40 | [ieee488](../../programs/ieee488), IEEE-488 GPIB/HPIB/IEC | a | controller, talker, listener | IEEE 488.1, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 41 | [ds2408](../../programs/ds2408), Maxim DS2408 | b | host | DS2408 data sheet, not opened |  |  |  | unfinished, missing: program, scored run of this version, all tests passed, negative control |
| 42 | [ac97](../../programs/ac97), Audio Codec '97 | a | controller, codec | AC'97 2.3, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 43 | [ltc26x7](../../programs/ltc26x7), Linear Technology LTC26x7 | b | host, DAC | LTC2607 data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 44 | [arm_etmv3](../../programs/arm_etmv3), ARM Embedded Trace Macroblock v3 | b | target, probe | ARM IHI 0014, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 45 | [xy2_100](../../programs/xy2_100), XY2-100(E) and XY-200(E) galvanometer protocol | a | controller, scanner | no public standard |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 46 | [ade77xx](../../programs/ade77xx), Analog Devices ADE77xx | b | host | ADE7758 data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 47 | [ssi32](../../programs/ssi32), Synchronous Serial Interface (32bit) | b | controller | no public standard |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |

28 protocols were not started. The full order is in [order.txt](order.txt).
<!-- draw_score.py: end -->
