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
- **Group a, new pin-level framing:** 12 passed, 1 at a reduced rate, 1 failed, 5 unfinished, 0 not started, of 19 in the pool. In their first scored run 17 of 17 had all tests green. Of the 12 passed, 6 are `X-NOPROTO` (a line code, a pulse or the state of parallel lines).
- **Group b, message formats and device commands:** 49 passed, 0 at a reduced rate, 1 failed, 6 unfinished, 0 not started, of 56 in the pool. In their first scored run 52 of 52 had all tests green.

Written by [draw_score.py](../../scripts/draw_score.py) from the runs of the workflow `draw`. RTL and gates: tests passed in the newest scored run.

| # | Protocol | Group | Roles built | Document | First scored run | RTL | Gates | Result |
|---|---|---|---|---|---|---|---|---|
| 1 | [amulet_ascii](../../programs/amulet_ascii), Amulet LCD ASCII | b | host processor, display | not open | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51831591500) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51831591500) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51831591500) | unfinished, missing: scored run of this version, all tests passed, negative control |
| 2 | [eeprom24xx](../../programs/eeprom24xx), 24xx I²C EEPROM | b | memory, controller | Microchip 24AA02 and 24LC64 data sheets, open | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51831591500) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51831591500) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51831591500) | **passed** |
| 3 | [stepper_motor](../../programs/stepper_motor), Stepper motor position / speed | a | controller, driver side | TI DRV8825 data sheet (open), Allegro A4988 (not opened) | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51831591500) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 4 | [onewire_network](../../programs/onewire_network), 1-Wire serial communication bus (network layer) | b | controller, device | Maxim application notes 126 and 187, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51831591500) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 5 | [seven_segment](../../programs/seven_segment), 7-segment display | a | display driver, reader | no standard; common segment names | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51831591500) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 6 | [maple_bus](../../programs/maple_bus), SEGA Maple bus | a | controller, peripheral | public notes by M. Comstedt, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | unfinished, missing: scored run of this version, all tests passed, negative control |
| 7 | [mcs48](../../programs/mcs48), Intel MCS-48 | a | program memory, CPU | Intel MCS-48 user's manual, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 8 | [parallel](../../programs/parallel), Parallel sync bus | a | sender, receiver | no standard | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 9 | [jtag_stm32](../../programs/jtag_stm32), Joint Test Action Group / ST STM32 | b | debugger | ARM IHI 0031 and ST RM0008, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 10 | [pan1321](../../programs/pan1321), Panasonic PAN1321 | b | host, module | PAN1321 AT command manual, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 11 | [ds28ea00](../../programs/ds28ea00), Maxim DS28EA00 1-Wire digital thermometer | b | controller, thermometer | Maxim DS28EA00 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 12 | [rgb_led_spi](../../programs/rgb_led_spi), RGB LED string decoder (SPI) | b | controller, LED driver | Worldsemi WS2801 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 13 | [spiflash](../../programs/spiflash), SPI flash/EEPROM chips | b | controller, flash | Winbond W25Q80DV data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | unfinished, missing: scored run of this version, all tests passed, negative control |
| 14 | [enc28j60](../../programs/enc28j60), Microchip ENC28J60 | b | host | Microchip DS39662, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 15 | [miller](../../programs/miller), Miller encoding | a | reader, card | ISO/IEC 14443-2, not open | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | unfinished, missing: scored run of this version, all tests passed, negative control |
| 16 | [avr_isp](../../programs/avr_isp), AVR In-System Programming | b | programmer | Atmel ATmega168 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 17 | [lfast](../../programs/lfast), NXP LFAST interface | a | sender, receiver | NXP and Infineon manuals (LFAST, HSCT), not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 18 | [x2444m](../../programs/x2444m), Xicor X2444M/P | b | controller | Xicor X2444 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 19 | [hdcp](../../programs/hdcp), HDCP over HDMI | b | source, sink | HDCP 1.4 and 2.2 specifications, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 20 | [sbus_futaba](../../programs/sbus_futaba), Futaba SBUS (Serial bus) | b | sender, receiver | no public document | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 21 | [nes_gamepad](../../programs/nes_gamepad), Nintendo Entertainment System gamepad | b | console, gamepad | no public document | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 22 | [adns5020](../../programs/adns5020), Avago ADNS-5020 | b | controller | Avago ADNS-5020-EN data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 23 | [cc1101](../../programs/cc1101), Texas Instruments CC1101 | b | controller | TI CC1101 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 24 | [sipi](../../programs/sipi), NXP SIPI interface | b | both ends | Infineon TC27x manual (HSSL), not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51835832174) | **passed** |
| 25 | [ook](../../programs/ook), On-off keying | a | sender, receiver | no standard | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | unfinished, missing: scored run of this version, all tests passed, negative control |
| 26 | [mlx90614](../../programs/mlx90614), Melexis MLX90614 | b | controller | SMBus 2.0 and Melexis MLX90614 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | failed: The decoder shows nothing for a correct SMBus read word: after the repeated start it waits for the address with the write bit. The second test shows it. |
| 27 | [ook_oregon](../../programs/ook_oregon), Oregon Scientific | b | sensor, station | no public document; amateur notes | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 28 | [mxc6225xu](../../programs/mxc6225xu), MEMSIC MXC6225XU | b | controller | MEMSIC MXC6225XU data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 29 | [rfm12](../../programs/rfm12), HopeRF RFM12 | b | controller | HopeRF RFM12B data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 30 | [signature](../../programs/signature), Signature analysis | a | analyser, source | HP Application Note 222, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 31 | [st25r39xx_spi](../../programs/st25r39xx_spi), STMicroelectronics ST25R39xx | b | controller | ST ST25R3916 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 32 | [spdif](../../programs/spdif), Sony/Philips Digital Interface Format | a | sender, receiver | IEC 60958-1, not open | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 33 | [cfp](../../programs/cfp), 100 Gigabit C form-factor pluggable | b | station | CFP MSA Management Interface Specification, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 34 | [arm_tpiu](../../programs/arm_tpiu), ARM Trace Port Interface Unit | b | target, probe | ARM IHI 0029, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 35 | [usb_request](../../programs/usb_request), Universal Serial Bus (LS/FS) transaction/request | b | host | USB 2.0 specification, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 36 | [ds243x](../../programs/ds243x), Maxim DS2432/3 | b | host | DS2432 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 37 | [ir_irmp](../../programs/ir_irmp), IR IRMP | a |  |  |  |  |  | unfinished, missing: program, chip test, drawn decoder, scored run of this version, all tests passed, negative control (the decoder needs the native IRMP library, which is not in the Python package) |
| 38 | [flexray](../../programs/flexray), FlexRay | a | sender, receiver | FlexRay 3.0.1 and ISO 17458-2, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | unfinished, missing: scored run of this version, all tests passed, negative control |
| 39 | [nrf24l01](../../programs/nrf24l01), Nordic Semiconductor nRF24L01(+) | b | host | nRF24L01+ product specification, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 40 | [ieee488](../../programs/ieee488), IEEE-488 GPIB/HPIB/IEC | a | controller, talker, listener | IEEE 488.1, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 41 | [ds2408](../../programs/ds2408), Maxim DS2408 | b | host | DS2408 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 42 | [ac97](../../programs/ac97), Audio Codec '97 | a | controller, codec | AC'97 2.3, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | reduced rate: 750 kHz, the document has 12.288 MHz |
| 43 | [ltc26x7](../../programs/ltc26x7), Linear Technology LTC26x7 | b | host, DAC | LTC2607 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 44 | [arm_etmv3](../../programs/arm_etmv3), ARM Embedded Trace Macroblock v3 | b | target, probe | ARM IHI 0014, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 45 | [xy2_100](../../programs/xy2_100), XY2-100(E) and XY-200(E) galvanometer protocol | a | controller, scanner | no public standard | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 46 | [ade77xx](../../programs/ade77xx), Analog Devices ADE77xx | b | host | ADE7758 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 47 | [ssi32](../../programs/ssi32), Synchronous Serial Interface (32bit) | b | controller | no public standard | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51840811204) | **passed** |
| 48 | [eeprom93xx](../../programs/eeprom93xx), 93xx Microwire EEPROM | b | controller, memory | 93C46 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 49 | [ad79x0](../../programs/ad79x0), Analog Devices AD79x0 | b | host | AD7910/AD7920 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 50 | [arm_itm](../../programs/arm_itm), ARM Instrumentation Trace Macroblock | b | target, probe | ARMv7-M Architecture Reference Manual, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 51 | [ad5626](../../programs/ad5626), Analog Devices AD5626 | b | host | AD5626 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 52 | [edid](../../programs/edid), Extended Display Identification Data | b | display, source | VESA E-EDID, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 53 | [ds1307](../../programs/ds1307), Dallas DS1307 | b | host, clock | DS1307 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 54 | [rtc8564](../../programs/rtc8564), Epson RTC-8564 JE/NB | b | host, clock | RTC-8564 application manual, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 55 | [atsha204a](../../programs/atsha204a), Microchip ATSHA204A | b | host | ATSHA204A data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 56 | [z80](../../programs/z80), Zilog Z80 CPU | a | bus master | Zilog Z80 CPU user manual, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 57 | [nunchuk](../../programs/nunchuk), Nintendo Wii Nunchuk | b | console, Nunchuk | no public standard | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 58 | [jtag_ejtag](../../programs/jtag_ejtag), Joint Test Action Group / EJTAG (MIPS) | b | probe | MIPS EJTAG specification, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 59 | [pwm](../../programs/pwm), Pulse-width modulation | a | generator, meter | no standard | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 60 | [nrf905](../../programs/nrf905), Nordic Semiconductor nRF905 | b | host | nRF905 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 61 | [pca9571](../../programs/pca9571), NXP PCA9571 | b | host, expander | PCA9571 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 62 | [pjon](../../programs/pjon), PJON | b | sender, receiver | PJON 13 protocol specification, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 63 | [st7735](../../programs/st7735), Sitronix ST7735 | b | host | ST7735 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 64 | [max7219](../../programs/max7219), Maxim MAX7219/MAX7221 | b | host | MAX7219 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 65 | [adf435x](../../programs/adf435x), Analog Devices ADF4350/1 | b | host | ADF4351 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 66 | [xfp](../../programs/xfp), 10 Gigabit Small Form Factor Pluggable Module (XFP) | b | module, host | INF-8077i, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 67 | [ltc242x](../../programs/ltc242x), Linear Technology LTC242x | b | host | LTC2421/LTC2422 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 68 | [midi](../../programs/midi), Musical Instrument Digital Interface | b | out, in | MIDI 1.0 specification, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 69 | [adxl345](../../programs/adxl345), Analog Devices ADXL345 | b | host | ADXL345 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [1 of 1](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 70 | [sdcard_spi](../../programs/sdcard_spi), Secure Digital card (SPI mode) | b | host | SD Physical Layer Simplified Specification, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 71 | [graycode](../../programs/graycode), Gray code and rotary encoder | a | encoder, reader | no standard | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 72 | [lm75](../../programs/lm75), National LM75 | b | host, sensor | LM75 data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 73 | [mrf24j40](../../programs/mrf24j40), Microchip MRF24J40 | b | host | MRF24J40 data sheet, not opened |  |  |  | unfinished, missing: scored run of this version, all tests passed, negative control |
| 74 | [tca6408a](../../programs/tca6408a), Texas Instruments TCA6408A | b | host, expander | TCA6408A data sheet, not opened | [all green](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51843484044) | **passed** |
| 75 | [lpc](../../programs/lpc), Low Pin Count | a | host | Intel LPC Interface Specification 1.1, opened |  |  |  | failed: The decoder takes the clock after START for START, and looks for the data of a write after SYNC (LPC 1.1, 4.2.1.12 and table 7). The second test shows it. |

0 protocols were not started. The full order is in [order.txt](order.txt).
<!-- draw_score.py: end -->

## 7. Proof of order

| What | Where | Time (UTC, 2026-12-25) |
|---|---|---|
| Hardware frozen | tag `rtl-freeze-2`, 2026-12-22. `git diff rtl-freeze-2 -- hw src` is empty | three days before |
| Rules and pool pushed | commit `6273586678c7021685c9070af2cfaea4d99ea910` | 17:44:33 |
| GitHub logs that the round does not exist, then waits | [run 51823921252](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51823921252) | from 17:44:34 |
| Scoring script, workflows and bench pushed | commits from `1215d47` on | 17:50 to 18:06 |
| Round 35139932 is published | drand quicknet, saved in [beacon.json](beacon.json) | 18:26:00 |

The randomness is `10e15847ae1f4ca9d308d9c01ed6d0ecdf05c997805471a31538cd983463099b`. Three relays gave the same value and its BLS signature is valid ([verify.py](verify.py)). Anyone can derive the order again with `python docs/draw/draw.py --check`.

What this does not prove: the pool was known before the draw, because it is the public list of decoders. The order was not. The rule against early work rests on the commit times and on the word of the author.

## 8. Attack

The workflow `draw attack` runs each protocol again with seeds 2 to 4, then seed 5 with a partner 1 % slow and seed 6 with one 1 % fast. [attack.md](attack.md) has the result of each protocol and every failure, written by [draw_attack.py](../../scripts/draw_attack.py). [attack_pairs.py](../../test/attack_pairs.py) sends two frames with the shortest pause to seven receivers: UART, I2C target, Miller, LFAST, Maple bus, FlexRay and on-off keying. The senders of several scored tests queue their frames back to back already.

The first scored runs were all green, and the attack still broke eight of the first 46 protocols. A green run with one seed says less than it seems to.

In the newest attack run of each protocol, 70 of 73 are green for all five seeds, and so are the seven back-to-back tests. The other three are `mcs48`, `lfast` and `pwm`, see below. 73 are the 75 of the pool without `ir_irmp` and `lpc`.

**Faults in programs, fixed.** The first three came out after a green scored run.

| Protocol | Fault | Fix |
|---|---|---|
| miller | The card receiver shifted two bits at once. When they crossed a 16-bit word, all later bits moved by one. 3 of 5 attack seeds showed it | One bit at a time |
| spiflash | The first bit of the status came too late at 500 kHz, with 4 of 5 attack seeds. The pull-up hid the same fault for the ID, which starts with a 1. The program claimed 700 kHz | Shorter path, limit now 400 kHz, and the test lets the free line show a late bit |
| flexray | The receiver lost the bit clock with a partner 0.5 % fast. With 6 clocks per bit the edge window of the DPLL is one clock, as the architecture says. FlexRay allows 0.15 % (from general knowledge), and that worked before | `IDLE_BITS` 0: every edge sets the clock. 1 % fast and slow both work |
| sbus_futaba | The receiver missed a byte that followed without a pause. Found while building | Fixed before its scored run |

**Faults in tests, fixed.** The chip was right.

- `maple_bus`: the bench peripheral made a 20 ns pulse before the end pattern when the last bit was 0.
- `ook`: the decoder prints one bit of the pause after a last 1, 0. The check did not allow it.
- `amulet_ascii`: the decoder stops with a ValueError at a character that is no hex digit. The negative control took that for a crash.

**Open.** These are not fixed.

- `mcs48`: the chip lets go of the data bus up to 200 ns after PSEN_N rises. The test allows 200 ns, so a CPU 1 % fast fails, with seeds 2 and 6. An engine cannot react faster. The chip can serve a 6 MHz part only without margin.
- `lfast`: with a partner 1 % fast the chip reads every frame right, and the sigrok decoder loses data. One other seed does it at 0.15 %.
- `pwm`: the meter shows the period of the partner, which is 1 % off. The test expects the nominal one. This is what a meter should do.

## 9. Faults of the decoders and of this round

**Decoders.** Found by comparing them with the document or with the chip's own reading. Where the result could still be compared, the test says what it leaves out.

- `mlx90614` expects written data where SMBus has a read. It prints nothing on a correct bus. Recorded as failed.
- `lpc` reads START one clock late and looks for the data of a write after SYNC. Recorded as failed.
- `amulet_ascii` reads the digits A to F of a word reply wrong.
- `xy2_100` reads 18-bit positions wrong.
- `rfm12`, `nrf905`, `xfp` and `avr_isp` stop with a Python error on some valid data: a frequency setting, a short channel command, AUX limits other than 0, a vendor it does not know.
- `lfast` loses bytes in a long run without an edge.
- `ltc26x7` and `ad79x0` divide by the highest code, not by the number of codes.
- `usb_request` calls an interrupt transfer a bulk transfer. `cc1101` labels a single read as the TX FIFO.
- `atsha204a` shows an answer only after a command. `jtag_ejtag` shows a data scan only at the next one.
- `lm75` does not follow the register pointer. `sdcard_spi` takes answers after a write for writes. `ltc242x` prints a voltage for a busy chip.
- `z80` and `signature` need a small change in how the test starts them under `pysigrok`. The decoder files are unchanged.

**This round.**

- **Most documents were not opened.** Only the documents marked open in section 6 were read here. The rest is general knowledge of the parts. The bench model and the program have the same author, so a shared mistake about a part stays hidden unless the decoder sees it.
- "First scored run" is not "first try". Tests were run locally until they passed, and only then in CI. Section 5 says so.
- Three tests had negative controls in tests without the ending `_negative`. The scorer refused them. The tests were renamed and run again; the rule was not changed.
- Four tests (`cfp`, `ds243x`, `ds2408`, `usb_request`) passed but did not name the program or the decoder where the scorer looks. They got a small edit each, with no change to what they test, and ran again.
- The first run of the workflow `draw`, [51824690699](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51824690699), failed because its request was empty. It has no protocol in it.
- `ir_irmp` is unfinished. Its decoder needs the native IRMP library, which is not in the Python package.
- `ac97` runs at 750 kHz. The document has 12.288 MHz. It is not counted as passed.
- No fault points to a hardware bug that the specification does not describe.
