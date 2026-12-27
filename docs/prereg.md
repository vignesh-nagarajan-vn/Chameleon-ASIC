# Preregistered protocols (blind challenge v2)

**Status: sealed in the night to 2026-12-21, opened on 2026-12-22. All 37 protocols pass ([results](#6-results)).** Sections 1 to 5 were written before the opening, and later remarks in them have their date. Decision D-31 in [PLAN.md](PLAN.md) section 14. The hardware was frozen on 2026-12-22 (tag `rtl-freeze-2`), before the opening. The list and the script that drew it are in [prereg/](prereg).

Chameleon's first judging criterion is flexibility: protocols the chip was not designed for. Protocols added after a freeze show this only if nobody picked them because the chip already handled them. This page fixes the method before the list is known to the RTL. A list of protocols was drawn by a written rule, sealed with a hash committed here, and will be opened only after the hardware is frozen again. Every protocol on it is then attempted in order and reported, passed or failed.

## 1. Timeline

| Step | Date | Evidence |
|---|---|---|
| List drawn and sealed | 2026-12-21, 02:44 local time | The SHA-256 in section 5, in the commit that adds this file |
| Hardware window for ISA v1.4 (D-28) | Dec 21 to 24 | Commits to `hw/` and `src/` |
| Hardware frozen | Gate G6, planned Dec 24 | Tag `rtl-freeze-2`. If G6 falls back, the fallback commit on top of tag `rtl-freeze` |
| List opened | After the freeze tag exists | A commit that adds `list.txt` byte for byte, plus the script that drew it |
| Protocols attempted | From the opening to G8 (Dec 29), then to Jan 16 | One commit series per protocol |

The plaintext list stays outside the repository until the opening. No session that works on `hw/` or `src/` is given it.

## 2. Counting rule

- **One protocol per specification.** A specification is the standard or datasheet that defines the pin-level signalling. Two decoders for one specification count once.
- **Roles.** A protocol counts once however many roles it has. Two roles (for example controller and target) count as two only if both are built and both pass.
- **Pin level only.** A message format carried unchanged on UART, SPI or I2C bytes (a sensor's register map, MIDI messages) is not a new protocol. It counts only if its specification adds pin-level framing of its own, such as a break field or a timed gap.
- **Not already built.** Protocols with a program in `programs/` at the time of sealing do not count. They were UART, SPI, I2C, USB low speed, CAN, WS2812, JTAG, SWD and PS/2.

## 3. How the list was drawn

The source is the decoder catalogue that the repository's sigrok oracle uses: every entry point in the group `pysigrok.decoders` of `pysigrok-libsigrokdecode` 0.0.2 (130 decoders). Using this catalogue means every listed protocol has an outside decoder that runs in our tests.

Each decoder was given one class, in this order of exclusion:

| Code | Excluded when |
|---|---|
| `X-DONE` | The protocol already has a program in `programs/` |
| `X-NOPROTO` | The decoder's subject is a measurement, a modulation or line code by itself, or the state of parallel lines, not messages framed in time |
| `X-UMBRELLA` | One decoder covers many unrelated protocols, so it has no single specification |
| `X-SAMEBITS` | The bit-level framing equals an implemented protocol, with only sideband lines added |
| `X-PINS` | One role needs more than 8 lines (one engine has 8 pins) |
| `X-RATE` | The specification allows no rate at or below 1.5 Mbit/s (or a 1.5 MHz clock). 1.5 Mbit/s is the fastest rate a Chameleon program had passed a chip test at when the list was sealed (USB low speed) |
| `X-STACK` | The decoder is stacked on another decoder and its specification adds no pin-level framing (section 2) |

Every decoder not excluded is on the list. The sealed file records the class of all 130 decoders, so a reader can check each one against this table. The list has 37 protocols.

**Order.** A random 32-byte salt was drawn with Python's `secrets.token_hex(32)` and written into the file. Protocols are sorted by the SHA-256 of the UTF-8 string `salt + sigrok_id`, in ascending hex order. That order is the implementation order. It was fixed before anyone saw which protocols would come first, so the easy ones cannot be picked first.

## 4. Pass criteria

A protocol passes when all of these are in the repository, on top of the frozen hardware:

1. **Program.** A `.cham` program in `programs/<sigrok id>/` with a README that states the roles built, the configuration, the rates tested and the limits.
2. **Chip test.** A cocotb test in `test/` that drives the generated Verilog only through the Tiny Tapeout pins, with the SRAM model, the way the demo board will. It passes at RTL and at gate level on the frozen netlist (the CI `gds` workflow).
3. **Outside decoder.** The sigrok decoder named in the list decodes the chip's pin waveform through `chameleon.oracle`, and the test checks the decoded values, not only that decoding ran.
4. **Negative control.** The same test corrupts the waveform or the data on purpose (a flipped bit, a bad checksum, a timing violation) and checks that the decoder or the test's own check reports it. A check that cannot fail does not count.
5. **No hardware change.** `git diff rtl-freeze-2 -- hw src` is empty except for logged bug fixes (B-xx in `docs/ai-log.md`) that do not exist for this protocol's sake.

**Clarified on 2026-12-22, before the opening (D-40).** Nothing above is relaxed.

- The gate-level runs of these protocols use the [blind workflow](../.github/workflows/blind.yaml), one job per protocol, on the netlist that the `gds` workflow made from the tagged commit. The `gds` job itself runs its tests one after the other and stops at six hours, which 37 more protocols would pass.
- [blind_score.py](../scripts/blind_score.py) applies the criteria to the CI results and writes section 6. Nobody types a result. No test may be skipped at either level.

**Clarified on 2026-12-22, after the opening (D-43).** The owner asked for more agents at once to save time. The list is dealt out in list order, one number to each worker in turn, and each worker takes its numbers in order. So several protocols are in work at the same time, but nobody chose which ones. One worker finished number 22 before number 14. The criteria and the scoring are unchanged. The workers' brief is [worker-brief.md](prereg/worker-brief.md). Afterwards each worker tests programs that another session wrote ([cross-test-brief.md](prereg/cross-test-brief.md)). One rule in the scoring script became stricter after the opening: a change to the shared bench `test/blind_bench.py` also voids earlier results.

Protocols are attempted in list order. A protocol that cannot pass is recorded as failed with the reason (for example, a decoder bug confirmed against the specification, or a chip limit) and the next one is started. Nothing is removed from the list. The result table goes in section 6 and in the write-up, with the count of passes out of 37.

## 5. The seal

The plaintext list is at `chameleon-sealed\list.txt` on the owner's machine, outside the repository, marked read-only. Its hash:

```
SHA-256 844c2ce928b46794e49ad742387073615232759b8f2a940df2541c7d6e111343
```

To check it after the opening, from the repository root:

```bash
sha256sum docs/prereg/list.txt
```

```powershell
Get-FileHash docs\prereg\list.txt -Algorithm SHA256
```

Both must print the hash above. The file uses LF line endings and no byte-order mark; `.gitattributes` keeps LF. The opening commit also adds `make_list.py`, the script that drew the list, and a check that re-derives the order from the salt and confirms that the classes cover the whole catalogue.

## 6. Results

<!-- blind_score.py: begin -->
**37 of 37 passed**, 0 failed, 0 unfinished, 0 not started. Written by [blind_score.py](../scripts/blind_score.py) from CI results.

| # | Protocol | sigrok id | Roles built | Chip tests, RTL | Chip tests, gate level | Result |
|---|---|---|---|---|---|---|
| 1 | Siemens SDA 2506 serial EEPROM protocol | [sda2506](../programs/sda2506) | controller; tested at 10 times the real rate | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 2 | HDMI-CEC | [cec](../programs/cec) | initiator, follower; tested at 250 times the real rate | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 3 | WPC Qi charger backscatter communication (2 kbit/s biphase) | [qi](../programs/qi) | power receiver (sends), power transmitter (receives); tested at 47 times the real rate | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 4 | PT2262-style remote control encoder frame | [rc_encode](../programs/rc_encode) | encoder, decoder; tested at 656 times the nominal rate | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 5 | Morse code, ITU-R M.1677 | [morse](../programs/morse) | sender, receiver; tested at 33 333 times 20 words per minute (sender) and up to 30 000 times (receiver) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 6 | EM4205/EM4305 RFID reader-to-tag commands | [em4305](../programs/em4305) | reader (commands on a gated carrier) and tag (command receiver); tested at 60 times the nominal 125 kHz | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 7 | National Semiconductor Microwire | [microwire](../programs/microwire) | controller, device (93C46 EEPROM) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 8 | Dallas/Maxim 1-Wire link layer | [onewire_link](../programs/onewire_link) | controller | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 9 | TI TLC5620 DAC serial interface | [tlc5620](../programs/tlc5620) | controller and DAC (device side), 1 MHz CLK | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 10 | NEC infrared remote frame (demodulated) | [ir_nec](../programs/ir_nec) | transmitter, receiver; tested at 500 times the nominal rate | [5 of 5](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [5 of 5](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 11 | Philips I2S audio bus | [i2s](../programs/i2s) | controller and target, both full duplex | [7 of 7](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [7 of 7](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 12 | MDIO / MDC, IEEE 802.3 clause 22 and 45 | [mdio](../programs/mdio) | station manager (clause 22 and 45), PHY (clause 22) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 13 | DMX512-A, ANSI E1.11, with break and mark-after-break | [dmx512](../programs/dmx512) | controller, receiver | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 14 | IEEE 1149.7 compact JTAG (two wire) | [cjtag](../programs/cjtag) | probe and target adapter (OScan1), at 0.78 MHz mean TCKC | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 15 | Time-division multiplexed audio (TDM) | [tdm_audio](../programs/tdm_audio) | controller, target (both full duplex) | [5 of 5](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [5 of 5](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 16 | SD card native SD-mode bus (CMD line) | [sdcard_sd](../programs/sdcard_sd) | host (CMD line) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 17 | Digital caliper 24-bit clocked serial output | [caliper](../programs/caliper) | caliper and reader; tested at 200 times the nominal rate | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 18 | Modbus RTU framing by silent intervals | [modbus](../programs/modbus) | client, server; tested at 49 times 19200 bit/s | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 19 | LIN bus, ISO 17987, with break and sync field | [lin](../programs/lin) | commander and responder; tested at 12 times the nominal rate | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 20 | TI SDQ single-wire interface | [sdq](../programs/sdq) | host, device; tested at the nominal rate and at 15 times the nominal rate | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 21 | Philips RC-5 infrared frame (demodulated) | [ir_rc5](../programs/ir_rc5) | transmitter, receiver; tested at 784 times the nominal rate | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 22 | Wiegand access-control interface | [wiegand](../programs/wiegand) | reader (26-bit, 34-bit and raw frames) and controller; tested at 100 times the nominal rate | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 23 | Aosong AM230x / DHTxx single-wire sensor bus | [am230x](../programs/am230x) | host, sensor (tested at 7.5 times the nominal rate) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 24 | STM8 Single Wire Interface Module | [swim](../programs/swim) | debugger (activation sequence tested at 6.25 times the nominal rate) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 25 | DCF77 time code (demodulated pulse signal) | [dcf77](../programs/dcf77) | time source and receiver; tested at 60000 times the nominal rate | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 26 | Atmel T55xx RFID reader-to-tag commands | [t55xx](../programs/t55xx) | reader, tag (downlink); tested at 60 and 30 times the nominal rate | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 27 | Sony SIRC infrared frame (demodulated) | [ir_sirc](../programs/ir_sirc) | transmitter and receiver; tested at 200 times the nominal rate | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 28 | PJON PJDL padded jittering data link | [pjdl](../programs/pjdl) | sender, receiver with synchronous response; tested at the nominal rate and at 16.25 times the nominal rate | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 29 | Siemens/Infineon SLE44xx synchronous memory card | [sle44xx](../programs/sle44xx) | reader; answer-to-reset at the real 50 kHz, commands at 8 times that rate | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 30 | SAE J1850 VPW, 10.4 kbit/s | [sae_j1850_vpw](../programs/sae_j1850_vpw) | node (transmitter with arbitration, receiver); tested at 15 times the nominal rate | [5 of 5](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [5 of 5](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 31 | DSI lighting interface (Manchester, 1200 bit/s) | [dsi](../programs/dsi) | controller, gear (tested at 100 times the nominal rate) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 32 | DALI lighting bus, IEC 62386 forward and backward frames | [dali](../programs/dali) | control device, control gear (tested at 64 times the nominal rate) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 33 | Atmel AVR XMEGA Program and Debug Interface | [avr_pdi](../programs/avr_pdi) | programmer, and target physical layer; 1 MHz | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [4 of 4](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 34 | USB Power Delivery BMC on CC | [usb_power_delivery](../programs/usb_power_delivery) | source, sink; tested at 300 kbit/s and at 4 times that rate | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [2 of 2](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 35 | Philips RC-6 infrared frame (demodulated) | [ir_rc6](../programs/ir_rc6) | transmitter and receiver, modes 0 and 6A; tested at 400 times the nominal rate | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 36 | Renesas SH Advanced User Debugger trace port | [aud](../programs/aud) | target and receiver in branch trace mode; tested to 3.75 and 2.5 MHz | [5 of 5](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [5 of 5](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
| 37 | EM4100 RFID tag data (demodulated, Manchester) | [em4100](../programs/em4100) | tag, reader; tested at 240 times (tag) and 120 times (reader) the nominal rate | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083479347) | [3 of 3](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52083482461) | **passed** |
<!-- blind_score.py: end -->
