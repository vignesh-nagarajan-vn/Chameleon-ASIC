# Firmware Verification by a Second Session

**85 faults found so far in programs that were believed to pass all their tests. 83 are fixed, and 2 are documented limits** ([the count](#a-late-host)). This page has them in the order in which they were found, so it starts with the first two rounds.

The session that wrote each protocol program also wrote the model of the device on the other side. One wrong reading of a standard could then sit in both and never show. So a second session wrote a second set of tests, from the standards and the program READMEs. It did not open the firmware, the RTL or the first tests. What it read is in [ai-log.md](ai-log.md), Notes on independence.

In the first two rounds it found 11 problems. The first session then fixed 9 of them; FV-03 and FV-11 stay as documented limits. Three broke a CAN rule on a shared bus, one broke an ARP rule, three make a receiver weaker than it should be (one CAN, two USB), and four were small timing or line deviations. Most of what was tried passed.

There are 69 tests in 15 modules (`test/test_indep_*_chip.py`). `scripts/check.sh` runs 54 of them with few cases; the other 15 are for long runs. The work had two rounds on 2026-12-22. The first covered CAN, ping, 10BASE-T, I2C, SWD, PS/2, SPI target and JTAG. The second repeated the long runs on the fixed programs and covered the rest of the library.

## Findings

Each finding has a test that asks for what the standard says. A test of an open finding is marked `expect_fail`: it is green while the bug exists and turns red when the bug is gone. Then the mark is removed. The table describes the programs as they were found. For the fixed ones, the test now passes without the mark.

| # | Program | What happens | What the standard says | Test | State |
|---|---|---|---|---|---|
| FV-01 | `can_node_tx` | After 9 or more dominant bits on the bus (error flags of several nodes on top of each other) the node can start again about 3.4 bits after the bus goes recessive. 6 to 8 dominant bits are handled right | ISO 11898-1: error delimiter of 8 recessive bits, then intermission of 3. So 11 | `chip_indep_can_after_flags` | Fixed: the idle flag of the lane follows an edge some clocks late, so the program looks at it twice |
| FV-02 | `can_node_tx` | A frame that nobody acknowledged is repeated 1.5 bits after its EOF. Each 1 at the end of the CRC takes one bit off. The lowest seen is 1.5 bits before EOF ends | Intermission of 3 recessive bits. A transmitter without an ACK also owes an error flag, which the README says is not sent | `chip_indep_can_no_ack_gap` | Fixed: the repeat waits for the end of the EOF. Measured 3.5 to 4.7 bits after it, over 33 repeats |
| FV-03 | `can_rx` | A dominant pulse of 17 ns or more on an idle bus, less than 8 bits before a frame, can lose that frame. Lost: 57 frames after 250 pulses | A start bit that is recessive again at the sample point is no start of frame. The bus stays idle | `chip_indep_can_rx_glitch` | Kept as a limit, in the program's README. The chip samples about half a bit off after the pulse. No firmware workaround was tried |
| FV-04 | `eth10_tx` | Some frames have a high pulse of 100 ns before the first preamble bit. It depends on when the host asks: 50 of 187 frames in one run | IEEE 802.3 clause 7 and 14: a frame starts with the preamble. A receiver loses preamble bits anyway, so little harm is expected | `chip_indep_eth10_tx_lead` | Fixed: the first data is ready before the line state changes |
| FV-05 | `ping_answer` | The ARP answer goes to the Ethernet source address of the request, also in its target hardware address field | RFC 826: to the sender hardware address in the packet (`ar$sha`). The two are equal for a normal host. They differ behind some proxies and bridges | `chip_indep_ping_arp_sender` | Fixed |
| FV-06 | `ps2_device` | CLK is high for 33.8 us before the parity bit and 26.2 us before the stop bit | 30 to 50 us | `chip_indep_ps2_clock` | Fixed: 30.0 us, and 33.8 us before the parity bit |
| FV-07 | `ps2_device` | A frame starts 19 to 23 us after the host lets go of CLK | CLK high for at least 50 us before the device sends | `chip_indep_ps2_after_inhibit` | Fixed: the program waits for CLK to stay high for 50 us |
| FV-08 | `can_tx` | Two frames queued together follow each other with 0 bits between EOF and the next start bit: 11 of 11 pairs at 60 clocks a bit, and the same at 97.3, 120 and 480 clocks | ISO 11898-1: intermission of 3 recessive bits | `chip_indep_can_tx_intermission` | Fixed: the 3 bits are part of the frame's tail |
| FV-09 | `usb_ls_tx`, `usb_ls_packets` | Two packets queued together are 1.00 bit times apart, from the end of SE0 to the next SYNC | USB 2.0, 7.1.18.1: at least 2 bit times | `chip_indep_usb_ls_tx_gap` | Fixed: 3 bits of J before a next packet |
| FV-10 | `usb_ls_rx` | A packet that stops without an EOP never ends. The program goes on receiving the idle bus, and the next good packet is lost in it. The same happens after a packet cut off with an EOP 6 to 13 bits after its start, before the PID is complete | USB 2.0, 7.1.9: seven 1s are a bit stuffing error, and the receiver ignores that packet, not the next one | `chip_indep_usb_ls_rx_no_eop`, `chip_indep_usb_ls_rx_line` | Fixed: the packet ends at `STUFF_ERR`, with a status word that says so |
| FV-11 | `usb_ls_rx` | The host cannot tell the status word at the end of a packet from a data word. DATA0 with the payload `55` and DATA0 with `55 80 80 00 00 AB 04` begin with the same two words | No standard. The README describes the words, and they are ambiguous | `chip_indep_usb_ls_rx_end_word` | Kept as a limit, in the program's README with what a host can do. A new format would change every user of the program |

FV-01 depends on where the program is in its loop. After a frame of another node, 9, 11 and 13 dominant bits did it and 10, 12, 14, 16, 20 and 24 did not. After the chip's own frame 9, 10 and 11 all did.

## What Was Tried

Two simulators ran the same tests on the committed Verilog, through the pins only. Icarus runs the short set in `scripts/check.sh`, and ran every test once at scale 1. Verilator 5.054 ran the long sweeps, about ten times faster. The counts are from the long sweeps. Every case is random and comes from the seed.

### Round One

| Program | Tried | Seeds | Verdict |
|---|---|---|---|
| `can_rx` | 2,400 random frames; one wrong bit in 1,802 frames, at every position; 1,040 frames with a dominant bit or flag after the CRC; 1,500 disturbances with several wrong bits, cut frames and noise; 1,200 frames with the sender up to 1% off; starting in the middle of a frame; a host that does not read | 101, 102, 203, 301, 302 | Pass, but FV-03. No damaged frame was delivered as good, and no good one was refused for another reason |
| `can_node_tx` | 2,000 random frames, compared bit by bit; 1,280 contests decided at each of the 32 arbitration bits; 1,500 frames asked for around the start of another one; 1,200 frames with a dominant bit forced on them; transceiver delays up to 125 ns each way | 101, 102, 203, 302, 305 | FV-01 and FV-02. Everything else passes. In the forced errors, cases with 9 or more dominant bits are left out and counted (47 of 1,200) |
| CAN node | Two other nodes with their own clocks and the chip, all sending at will: 1,396 frames; 13 bit times from 60 to 240 clocks | 101, 102, 302 | Pass. Each frame arrived once |
| `ping_answer`, `ping_send` | 1,000 random requests; ICMP checksums at the edges of ones' complement; 640 headers with one wrong bit; 1,400 damaged frames, each followed by a good request; 1,260 requests at the shortest gap; frames under 64 and over 1518 octets | 201, 202, 203, 302, 304, 305 | FV-05. Everything else passes. Of the requests at the shortest gap 1,189 were answered and the other 71 were counted in `dropped` |
| `eth10_rx` | 300 frames with short and long preambles; 270 damaged frames; every length from 9 octets under to 19 over the buffer | 202 | Pass |
| `eth10_tx` | 227 random frames | 202 | FV-04 |
| `i2c_target` | 120 random transfers with repeated START; all 128 addresses; 60 void messages | 301 | Pass. A void message, which UM10204 forbids, always costs the next transfer |
| `i2c_transfer`, `i2c_controller` | 60 random transfers of several messages, with stretched clocks and refused bytes | 301 | Pass |
| `swd` | 800 reads and writes at two clock rates, answered with OK, WAIT, FAULT or bad parity; no target at all | 301 | Pass |
| `ps2_device` | 64 bytes; CLK held low between frames | 301 | FV-06 and FV-07. Every byte and parity bit was right |
| `spi_target` | 300 selections of 0 to 4 bytes, some cut in the middle of a byte; clocks while not selected | 301 | Pass |
| `jtag` | Random TMS and TDI, 1 to 100 clocks; IDCODE and BYPASS with pauses | 301 | Pass |

### Round One Again, on the Fixed Programs

Seed 401 at scale 20 ran every test of `can_rx`, `can_node_tx`, `ping_answer`, `eth10_tx` and `ps2_device`, with the 11 that the short set skips. Seed 402 at scale 40 ran the seven tests closest to the fixes. No new finding. FV-03 still fails as expected: 104 frames lost after 500 pulses.

| Program | Counts, seed 401 and 402 |
|---|---|
| `can_node_tx` | 1,200 frames with a forced dominant bit, now with no case left out; 546 repeats without an ACK, 3.27 to 4.67 bits after EOF; 448 contests; 500 races |
| `can_rx` | 500 disturbances with 520 frames delivered; 400 frames with the sender off in rate |
| CAN node with two others | 1,093 frames |
| `ping_answer` | 1,200 random requests; 640 headers with one wrong bit; 400 damaged frames; 1,080 requests at the shortest gap, 1,024 answered and 56 counted in `dropped` |
| `eth10_tx` | 1,022 frames, none with an extra pulse |
| `ps2_device` | 124 bytes; CLK high for 30.0 us and 33.8 us; first edge 78.8 to 82.6 us after the host lets go |

### Round Two

| Program | Tried | Seeds | Verdict |
|---|---|---|---|
| `uart_tx` | 1,230 bytes from 9,600 baud to 7.5 Mbaud, singly and back to back | 403 | Pass |
| `uart_rx` | 2,310 frames from 9,600 baud to 1 Mbaud with senders 2% off, bad stop bits and breaks; clock error in steps of 0.5% at 160 phases of the start edge | 403, 406 | Pass. At 500 kbaud senders from 2.5% slow to 2.5% fast work at every phase |
| `lane_uart_tx`, `lane_uart_rx` | 1,000 bytes sent at 8.68 to 520.83 clocks a bit; 1,800 received from senders up to 2% off, one part with a slow engine | 403 | Pass |
| `spi_controller` | 1,250 bytes both ways at 5 clock rates; a host that does not read | 403 | Pass |
| `spi_stream` | 30 selections of 1 to 40 bytes at 3 clock rates, with a TX FIFO that runs dry | 403 | Pass |
| `can_tx` | 1,000 frames before the fix and 1,000 after it, at 4 bit times; 119 pairs queued together after it | 403, 406 | FV-08. Every frame was right by itself. After the fix the gap is 3.0 bits |
| `capture`, `replay` | 60 captures of pins that change at any clock; 60 replays, exact to the clock; 30 captures played back | 403 | Pass. The first sample is at most one sample period after the trigger |
| `ws2812`, `ws2812_framebuffer` | 80 frames of 1 to 3 times 4 LEDs; 50 tables rewritten while a frame runs | 403, 405 | Pass. High for 333 to 399 ns (0) and 866 to 933 ns (1) |
| `usb_ls_tx`, `usb_ls_packets` | 800 data packets of 1 to 8 bytes; 1,600 tokens, data packets and handshakes in random order; half of each on the fixed programs | 405, 407 | FV-09. SYNC, PID, stuffing, both CRCs and EOP were right in all |
| `usb_ls_rx` | 1,800 packets of every kind from senders up to 1.5% off, with edges up to 75 ns early or late and one wrong bit in some; keep-alive, bus reset and packets cut off | 1, 405 | FV-10 and FV-11. Every whole packet arrived unless it followed a broken one, and `CRC_OK` was right for every data packet. On the fixed program 600 more packets pass, and a good packet arrives after each of 240 keep-alives, resets and cut packets (407) |

One failure in round two looked like a finding and was not. `uart_rx` read a byte wrong with a sender 2% fast. A trace showed that the RX FIFO was full at that moment, which the README names as a limit: the host model read slower than the line sent.

Where an outside judge exists it reads the same pins. sigrok's `can` decoder read 958 of 1,500 of the frames the chip sent. It cannot judge remote frames and a DLC above 8. scapy computed the checksums of the ping answers again, for 400 requests. It showed one difference that is not an error: when the ICMP sum of an answer is zero, the chip sends 0xFFFF and a new sum gives 0. A receiver that sums the packet accepts both (RFC 1624 section 3).

## README Gaps

A program had to be set up from its README. Where that was not enough, or where the measured behavior was not written down, the README now says so.

- `can`: RXD and TXD must be separate nets; the ACK route; what the RX words mean; what happens when the host does not read.
- `swd`, `jtag`, `ps2`: the engine settings were missing. `swd` also needs idle clocks from the host after a transfer.
- `10base_t`: a frame that fills its buffer exactly is called too long.
- `ping`: lengths and ICMP codes that are answered or not; the checksum 0xFFFF.
- `i2c_target`: the void message.
- `usb_ls`: the word formats, the engine settings and the lane registers were only in the program headers. The coordinator supplied them, and they were checked at the pins.
- `ws2812`, `lane_uart` and `can_tx`: the engine settings or lane registers.
- `capture_replay`: `replay` does not turn on output enables, and the trigger is looked at once a tick.

## Mistakes of These Tests

The new tests were wrong more often than the firmware. Each disagreement was checked against the standard before it was called a finding. Some examples:

- RXD and TXD were one wire at first, so the chip never lost a contest.
- Two nodes sent the same ID, which CAN forbids.
- The ARP judge took the address from the Ethernet header, the same mistake as in the firmware. Checking it against RFC 826 is what showed FV-05.
- The USB host model read `CRC_OK` after handshakes, which have no CRC, and found the end of a packet by the look of its status word. That is how FV-11 showed.
- Verilator reads unwritten SRAM as 0. Icarus reads it as X, and showed that the CAN host model read words the chip had not written.

## Third Round: the Sealed List

On 2026-12-22 the workers that wrote the sealed-list programs began to test each other's ([brief](prereg/cross-test-brief.md)). Each used the program's README and its own source, not the `.cham` file and not the first tests. The tests are `test/test_cross_*_chip.py`; `scripts/check.sh` runs all of them. The round was cut short by a usage limit. The findings came after the scoring runs had started, and a change to a program voids its result, so they were first left open.

All ten were fixed on the same night by another session, which could read the programs. It checked each rule against its source where one could be had: the ATA5577C and TLC5620 data sheets, the EM4205/EM4305 data sheet and the LIN 2.2A specification were opened for this. The table describes the programs as they were found. Every test now passes without its `expect_fail` mark.

| # | List | What happens | Against | Test | State |
|---|---|---|---|---|---|
| FV-12 | 26 `t55xx`, reader | The write gap is 24 field clocks. A real ATA5577C may refuse the commands | ATA5577C data sheet DS70005357B: 8 to 20, typical 10. The README's 8 to 30 is from the T5557. A fix also needs another setting of the sigrok decoder, whose default minimum is 20 | `cross_t55_reader_write_gap` | Fixed: 10 field clocks. The first test sets sigrok's minimum to 8 |
| FV-13 | 22 `wiegand`, controller | A 64-bit frame loses its 33rd bit. Lengths 1, 26, 31, 32, 33, 37, 62 and 63 are right | The program's README: up to 64 bits | `cross_wiegand_64_bits`, `cross_wiegand_64_bits_fast` | Fixed: the frame is kept before the sample that shows its end |
| FV-14 | 9 `tlc5620`, DAC side | A frame whose first clock rises 50 or 100 ns after LDAC loses its first bit. 250 ns works | All 11 bits have to be taken. SLAS081E, recommended operating conditions, sets no time from LDAC to CLK | `cross_tlc5620_dac_frame_after_ldac`, `cross_tlc5620_dac_ldac_near_clk` | Fixed: no path looks away from CLK for longer than it is high at 1 MHz. Checked from 0 to 950 ns |
| FV-15 | 19 `lin` | After a break with no sync field, the next break is taken for a bad sync field and that frame is lost | LIN 2.2A, 2.3.1.2 and 2.5.2.1: a node detects break and sync in any state | `cross_lin_break_after_lone_break` | Fixed: a byte of all low bits in place of the sync field is timed on as a break |
| FV-16 | 18 `modbus`, receiver | A low pulse of a quarter bit on the idle line is read as a character, and a good frame 3.5 characters later is lost | Usual UART practice; the Modbus guide has no rule | `cross_modbus_rx_start_glitch`, `cross_modbus_rx_glitch_after_frame` | Fixed: the start bit is looked at again after 9/16 bit. A limit is left, in the README: noise right after a frame can lengthen the silence it needs |
| FV-17 | 26 `t55xx`, tag | A field-on time of 32 clocks is refused | ATA5577C: 16 to 32 for a 0. The README says 16 to 31 | `cross_t55_tag_longest_zero` | Fixed: 16 to 32 |
| FV-18 | 6 `em4305`, reader | For a 0 the field is on for 16 periods and off for 16, right at the tag's switching point | Data sheet 4205-4305-DS-01, page 9, proposes 18 on. A margin, not a hard limit | `cross_em4305_field_on_18` | Fixed: 18 on and 23 off. Page 9 says that a stop of up to 23 periods is more robust than 14 |
| FV-19 | 15 `tdm_audio`, controller | The frame length cannot be set as documented. The label `frame` is on the wrong instruction, so the host's write damages the program. The default of 128 bit clocks works | The program's README | `cross_controller_frame_length` | Fixed: the label is on the `set y` |
| FV-20 | 13 `dmx512`, receiver | With a mark after break of 8 us and bits of 3.92 us, start code 0 is read as 0x80 at some phases of the edge. 12 us works | ANSI E1.11, table 7, allows both values together. The first test has both in one packet and passes, so it takes more phases of the edge to see it | `cross_dmx512_rx_shortest_mark_fast` | Fixed: the program is back at the line 2 us earlier |
| FV-21 | 13 `dmx512`, receiver | A packet is cut inside a slot and the low runs into the break: the whole next packet is lost | ANSI E1.11, definition 3.3 and table 7. A compliant controller does this only after a restart or a hot plug | `cross_dmx512_rx_break_inside_a_slot`, `cross_dmx512_rx_break_at_every_bit` | Fixed: the break is timed from the last 1 of the cut slot, so 88 us is enough at any bit |

The fixing session added five tests to these modules: the second test in the rows of FV-13, FV-14, FV-16 and FV-21, and `cross_lin_header_cut_after_sync`, which guards the code changed for FV-15 and passed before too. These five are not independent, because their author had read the programs. The other four fail on the old programs. Two cases were tried once and are not in the modules: a Modbus frame over the length limit (with the limit lowered to 8 bytes) and TDM frames of one word.

Not tested, but seen while reading: `lin` gives no word for a response that a new header cuts short. The `wiegand` controller takes a line held low for 8 ms as a normal bit.

This round reached 28 of the 37: every number except 1, 3, 12, 20, 24, 28, 32, 34 and 36, which are the fourth round. For numbers 5, 6, 10, 13, 18, 21, 26, 30 and 37 the tester opened a standard, a data sheet or a published description. The others rest on the README, search extracts and general knowledge, which is weaker. `sle44xx` is the weakest. All ran at RTL with one seed.

## Fourth Round: the Last Nine

On 2026-12-23 a session that had opened none of the nine remaining programs, nor their first tests, wrote 43 tests for them (`3715b91` holds the tests from before it read the firmware). For `aud` and `sda2506` it had the manual and the data sheet the programs were written from, for `pjdl` the published specification. The other six rest on the READMEs and general knowledge. The limits behind FV-23 and FV-24 were looked up afterwards and are right. So are the tests' preamble of 11 to 25 bits for `qi`, and the bit formats and refusal rules of `swim` (ST UM0470 Rev 4).

Four programs came out clean: `mdio`, `sdq`, `swim` and `dali`. Five had one fault each. The same session then read those five programs and fixed them. The table describes them as they were found. Each test in it fails on the old program and passes on the new one.

| # | List | What happens | Against | Test | State |
|---|---|---|---|---|---|
| FV-22 | 36 `aud`, target | When AUDRST goes low, the address that is going out runs to its end, up to 2.2 us | SH7058 manual Rev. 3.0, 20.2.1: a low AUDRST resets the AUD | `cross_aud_reset_stops_output` | Fixed: the loop looks at AUDRST in every cycle |
| FV-23 | 3 `qi`, sender | The last bit of the preamble is 525 us long | 2 kHz with 4 %, so 480 to 520 us a bit. The rule is quoted in NXP AN4701, section 2 | `cross_qi_send_clock` | Fixed: 500 us |
| FV-24 | 34 `usb_power_delivery` | A message that begins 25 us after a GoodCRC is not heard, because the port waits for 26.7 us of quiet | tInterFrameGap is 25 us or more, from the end of the last bit. Also in the timing table of TI's TUSB422 (SLLSEW6C) | `cross_usb_pd_gap_after_goodcrc` | Fixed: it listens after 20 us, and still sends after 26 |
| FV-25 | 28 `pjdl`, receiver | A sender 1.8 % fast loses its frame after two bytes. The loop needs 182 ticks from pad to pad and a byte has 184, so it falls behind with each byte | PJDL v5.0, table of tolerances: pad and nonet may each be 3 us short in mode 4, together 2 % of a byte | `cross_pjdl_receive_both_short`, `cross_pjdl_receive_fast_sender` | Fixed: the loop needs 178 ticks |
| FV-26 | 1 `sda2506` | D is held for one tick after the clock falls. The tick is 2.5 us on average, but every other one is 2.47 us | Data sheet of 06.94, page 21: data hold 2.5 us or more | `cross_sda2506_real_rate` | Fixed: the README's divider is now 40.0, a tick of 2.67 us |

FV-25 is the one that would have hurt in use, and the first test could not see it: its frames were too short for the error to add up.

`cross_pjdl_receive_fast_sender` was written after the program was read. The other 43 were not. Several of them were wrong at first, and the program was right:

- The model of the EEPROM answered 5 us after the clock. The data sheet says 2.5.
- The Qi clock test failed for a reason of its own, a dropped edge, while it was marked `expect_fail`. The 525 us had been measured by a separate probe. **A test that is expected to fail can fail for the wrong reason**, so all five were run again on the old programs and the reason was read.
- The host of the PJDL bench was too slow at 16 times the real rate, and the FIFO ran over.
- One jitter value for USB PD was larger than the clock recovery takes at four times the rate, and had no source.

What each of the four clean programs was put through is in its README. All ran at RTL with at least two values of `BLIND_SEED`.

## Fifth Round: the Keyboard That Linux Accepts

The firmware of the Linux demo (`demos/usb/firmware/usb_dev.cham`) was the last one from before the sealed list without a second reader. On 2026-12-23 a session that had not opened it wrote a USB host that is awkward in legal ways: it loses ACKs, gives up in the middle, talks to other devices, resets the bus and sends the keep-alives of a real port (`test/test_cross_usb_keyboard_chip.py`, committed in `a502de4` before the firmware was opened). It rests on general knowledge of USB 2.0 and HID 1.11.

Descriptors at every length, key reports with lost ACKs, the change of address, broken packets, the boot protocol and response times were right. Five things were not. Linux had met none of them.

| # | What happens | Against | Test | State |
|---|---|---|---|---|
| FV-27 | The key endpoint cannot be halted: SET_FEATURE and CLEAR_FEATURE are refused | USB 2.0, 9.4.5: an interrupt endpoint has the halt feature | `cross_usb_keyboard_halt` | Fixed |
| FV-28 | GET_INTERFACE is refused | 9.4.4: a configured device answers with 0 | `cross_usb_keyboard_get_interface` | Fixed |
| FV-29 | A second configuration is described, with the data of the first. The device says it has one | 9.4.3: a descriptor that does not exist is an error | `cross_usb_keyboard_second_configuration` | Fixed |
| FV-30 | The key endpoint answers NAK before the device is configured | 9.1.1: only endpoint 0 exists then | `cross_usb_keyboard_unconfigured` | Fixed: STALL |
| FV-31 | If the data after a token do not come, the next SETUP is lost | 8.7.2: the device gives up after 18 bit times | `cross_usb_keyboard_token_without_data` | Fixed: the next packet may be a token at any time |

**The first test had FV-30 in it.** It expected a NAK from the key endpoint before configuration, and so agreed with the firmware. That is the reason for a second reader.

**The first fix of FV-31 was not enough.** The firmware then knew a token when it came in place of data, but still had a timeout of 40 bit times there. A token that began just before the timeout was lost. The test had one gap, 30 bit times, and by luck one of its three cases met the timeout. Now the firmware has no timeout in that place, and the test sweeps the gap.

After the fixes, Linux enumerates the keyboard and reads its line as before. These tests run at RTL only.

**All second tests with a new seed.** On 2026-12-23 all 220 second tests ran again with another random seed. One failed, `cross_target_wide_fs`, and the fault was in the test: its bus model always sent the last bit of a run as 0. With an odd last word the program was right and the test was not. It is fixed, and passes with four seeds. A run of all 220 with one more seed passed.

## Sixth Round: the Breakpoint Programs

On 2026-12-23 a session on another machine tested `i2c_break` and `uart_break`. Its two test writers worked in copies of the repository without the first tests, the demos, the bus models and the git history. They committed 30 tests before anyone opened a program (`e34a7fb` and `2b32cbb`). The serial tests rest on UART data sheets, the I2C tests mostly on general knowledge, because NXP's specification could not be opened. For each test, its writer broke something once in a copy and saw it fail.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-32 | `i2c_break` | A read that goes on without a pointer passed a breakpoint for a device that counts its registers up | The README, and the current address read of EEPROMs | `cross_i2c_break_linear_goes_on` | Fixed |
| FV-33 | `i2c_break` | A register pointer sent to one device also counted for another one. A read stopped at a register it was not at | The README: one register of one device | `cross_i2c_break_other_pointer` | Fixed. The program keeps one pointer, so such a read now does not stop. The first fix was incomplete, see FV-47. With `wirebreak.positions` it keeps one for each device, and the read stops where it should (`chip_i2c_break_positions`) |
| FV-34 | `i2c_break` | A read from register 0xFF on passed register 0x00 without a stop | A device with 256 registers goes on at 0 | `cross_i2c_break_linear_wrap` | Fixed |
| FV-35 | `uart_break` | A low pulse of a quarter bit became a byte that nobody sent, and spoiled the bytes behind it | UART practice: a start bit is checked again half a bit later. FV-16 was the same fault | `cross_uart_break_glitch` | Fixed |
| FV-36 | `i2c_break` | The count past 0xFF went into the device address. A read of device 0x50 stopped on a breakpoint for a write to 0x51 | The wrong device and the wrong direction | `cross_i2c_break_linear_next_device` | Fixed. Found in the program, after the blind tests |

The recorded sessions of the demos do not change: they need a pointer in every read, and have one. `i2c_break` grew from 196 to 218 words and `uart_break` from 97 to 98.

## Random Traffic on a Damaged Cable

`programs/usb_break` was written on 2026-12-23 and has a second reader too (next section). Its own author gave it [faults.py](../demos/usb-break/faults.py): random reports, breakpoints, edits and requests, with packets damaged in all four directions. The first runs found three faults, all fixed before the first commit:

- A breakpoint matched bytes that a short report did not have: its CRC, or what an earlier report had left there.
- After a lost packet the chip asked the device for a report that the computer had not asked for, and gave it to the wrong endpoint.
- When the device's ACK to a SETUP was damaged, the chip sent the SETUP again and overwrote the data that the computer had sent meanwhile.

The directed tests had passed with all three in place.

## Seventh Round: Breakpoints in a USB Cable

On 2026-12-23 a session that had not opened `programs/usb_break`, its first test or the files of its demo wrote a computer and a device for the two ends of the cable (`test/test_cross_usb_break_chip.py`, committed in `4d7fd4d` before the program was opened). Both use all the room that the standard gives: clocks 1.5 % off in opposite directions, the shortest and the longest gaps, packets lost and damaged in every direction, a new SETUP in the middle of a transfer, and bus resets at any moment. Each test compares what one end sent with what the other got. It rests on general knowledge of USB 2. The commit messages of this round say FV-32 to FV-37: the numbers were taken by the sixth round at the same time.

Transfers of every length, STALL, two report endpoints, an interrupt OUT endpoint, packets for other addresses, edits, four breakpoints at once and breakpoints that change under traffic were right. So was a stop of 3.4 ms. Six things were not:

| # | What happens | Against | Test | State |
|---|---|---|---|---|
| FV-37 | The computer resets the bus at a stop. When the debugger then lets the report go, the computer gets it after the reset | The README: the held report is lost. 9.1.1: a reset puts the device back to its default state | `cross_usb_break_reset`, `cross_usb_break_reset_old_report` | Fixed: a release without a held report does nothing |
| FV-38 | The bus is reset while the device sends a report. It comes out after the reset, also with no breakpoint set | The same rule | `cross_usb_break_reset_old_report` | Fixed: the state is cleared when the reset ends, not when it begins |
| FV-39 | A device that does not answer a SETUP: the computer gets NAK for ever, and the chip repeats the SETUP for ever | The README: silence passes. 8.6: a host gives up after three errors | `cross_usb_break_silence` | Fixed: three tries |
| FV-40 | After a packet that ends too early, the next token gets no answer | 8.3 and 8.4: a valid token for the device is answered | `cross_usb_break_computer_errors`, `cross_usb_break_cut_packets` | Fixed: every wait for a byte also looks for the end of the packet |
| FV-41 | Lines that change 30 ns apart stop all traffic | 7.1.4 and TLST in table 7-10: SE0 of up to 210 ns between two bits is no end of packet | `cross_usb_break_skew` | Fixed: SE0 counts when it is still there 5 ticks (333 ns) later |
| FV-42 | A reset begins where a token would end. The chip answers the token after the reset, unasked, and polls the device at address 0 | 8.3 and 9.1.1: no token came after the reset | `cross_usb_break_reset`, `cross_usb_break_reset_old_report` | Fixed: a SE0 that was a reset ends the token |

**FV-41 matters most on a board.** In a simulation both lines change in the same instant. On a cable they cross slowly, and two pins never switch at quite the same voltage. The chip's data come from one line, so only the search for the end of the packet was wrong. `programs/usb_ls` and the keyboard of the Linux demo had the same loop. They are in the next section.

**What came after the program was opened.** FV-38 was found by reading, while FV-37 was diagnosed. FV-42 came out of the committed reset test with a new seed. `cross_usb_break_reset_old_report` and `cross_usb_break_cut_packets` were written then, and both fail on the old program. The first fix of FV-40 was wrong: it reached the CRC reset a few ticks too late, a bit has only ten, and most of the tests failed at once.

**Damaged on purpose.** Eight copies of the fixed program, each with one rule broken, all fail: any packet taken as an ACK, no CRC16 check, old bytes behind a short report, an old answer after a new SETUP, a keep-alive every 5 ms, one look at SE0, one try for a SETUP, an address that changes too early. Two of them passed at first, so `cross_usb_break_new_setup` and `cross_usb_break_device_errors` got a directed case each.

## The Loop of FV-41 in Two Older Programs

On 2026-12-23 another session tested `usb_ls_rx` and `usb_dev`, the keyboard of the Linux demo, with lines that change 15, 30, 60, 120 and 205 ns apart. Each program was tried in four ways: D- first, D+ first, SE0 at each change, and SE1 at each change. This time the programs were read first, because the fault was known. Both had it.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-43 | `usb_ls_rx` | Lines that change 15 ns apart cut packets into pieces | TLST in table 7-10, as in FV-41 | `chip_indep_usb_ls_rx_skew` | Fixed: SE0 counts when it is still there 5 ticks (333 ns) later |
| FV-44 | `usb_dev` | Lines that change 15 ns apart: no answer to a SETUP. After packets for others it listened too early | The same | `cross_usb_keyboard_skew_dm_first`, `_dp_first`, `_se0` | Fixed in the same way, in the data loop and where it skips a packet |
| FV-45 | `usb_dev` | Lines that change 205 ns apart, also with SE1 only: no ACK for the status stage | The same | `cross_usb_keyboard_skew_se1`, `_se0` | Fixed: the CRC reset comes 5 ticks after the PID and not 8 |

**FV-45 is not about SE0.** The chip takes its data from D- alone. When D- falls late and rises on time, two samples are only 27 clocks apart, and not 40. After a DATA1 PID the firmware needed 8 ticks of 4 clocks to reset the CRC. The first bit of the data was then lost to the CRC, and a good packet was dropped.

A copy of the firmware with FV-44 fixed in the data loop only still answered in the middle of a packet for another device. The test puts the bits of a SYNC and a token in such a packet. After the fixes Linux enumerates the keyboard and reads its line as before. The new tests run at RTL only, and the recorded runs of the demo used the older firmware. The second look costs speed that USB does not use: `usb_ls_rx` now works up to 3.00 Mbit/s and not 3.53 ([rates.md](rates.md)).

## A Sender That Holds the Line Too Long

`demos/usb/sim` has a test of host and chip on one pair of wires, `shared_pair_both_ways`. No regular check ran it, and it had failed since the fix of FV-09 without anyone noticing.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-46 | `usb_ls_tx`, `usb_ls_packets` | After a packet the chip drives J for 3 bit times. The other side may answer after 2, so for one bit both can drive the line | 7.1.13.2: the sender drives J for one bit time and lets go | `shared_pair_both_ways` | Fixed: one bit of J, then a pause with the line released |

The keyboard and the breakpoint program have their own code for this and let go in time when they answer the computer. `scripts/check.sh` runs the test now.

## Transfers That End Early in `i2c_break`

Found on 2026-12-23 in the session that built reverse execution. The three finders had not written the program: a tester of the new feature, a judge who went through the claims, and a blind tester who compared about 600 random transfers with a direct bus.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-47 | `i2c_break` | After a pointer to one device, a read of another without a pointer lost its address. A breakpoint could stop on the wrong byte | The README: one register of one device | `chip_i2c_break_no_pointer` | Fixed |
| FV-48 | `i2c_break` | A read that ends before its first byte, as an SMBus quick read does, lost the next transfer | A direct bus | `chip_i2c_break_cut_read` | Fixed |
| FV-49 | `i2c_break` | A STOP or START in the ninth clock of a byte that no device acknowledged was missed, and the next transfer was lost. A bus clear with nine clocks can end this way | A direct bus | `chip_i2c_break_cut_ack` | Fixed |

Each test fails on the program from before its fix. The program has 230 words now.

## A Third Look at `uart_break`

On the same day a tester who had not opened the program, its tests or its demo wrote 41 tests for it, against a direct wire ([test_blind_uart_break_chip.py](../test/test_blind_uart_break_chip.py), committed before the program was opened). They cover clocks 2 % off, gaps, breaks, missing stop bits, glitches, edits at both ends of the ring, and breakpoints that change under traffic.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-50 | `uart_break` | The receiver holds the line while a byte waits in the chip. A breakpoint set for that byte at that moment did not stop it, because each byte was compared once | The README: a stop comes before each byte that matches | `chip_blind_uart_break_set_while_paused`, `chip_uart_break_slots_in_pauses` | Fixed: the byte is compared until it leaves, and still stops once |

The size stays at 98 words. Two more tests failed because the README was not exact: the first byte counts as the start of a line, and bytes can start every 10.0 bits, not 10.1. The README is corrected, and the test file says which expectations changed. No byte was lost, doubled or changed within the documented limits.

## Five Programs Against a Data Sheet

On 2026-12-24 a session compared five sealed programs that had never been compared with a document: `cec`, `onewire_link`, `tdm_audio`, `sdcard_sd` and `dsi`. It read the programs first, then the documents ([standards.md](standards.md)). Four had no fault. The fifth had one, in two places.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-51 | `onewire_link`, controller | In overdrive the line was high for 1.73 us between a written 0 and the next slot, and for 2.47 us between a slot and a reset pulse | DS2431 data sheet, recovery time: 2 us, and 5 us directly before a reset | `cross_onewire_recovery` | Fixed: a slot has 82 ticks and not 78, and a reset waits 32 ticks more |

The first test and the second test had both asked for 1 us, from memory. That is what the DS18B20 needs at standard speed. This is what a data sheet finds and a second reader without one does not.

`cross_controller_codec_timing` is also new. A codec with the worst timing of two data sheets talks to `tdm_controller` at its highest clock. It passed at once.

## Second Judges and New Seeds

On 2026-12-24 a session in a cloud container tested the sealed programs with software that had not judged them before ([second-judges.md](second-judges.md)), ran 11 slow ones at their real rate ([real-rate.md](real-rate.md)), and repeated the random tests with new seeds ([seed-runs.md](seed-runs.md)). It found three faults and wrote a test for each. Another session made the fixes.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-52 | `modbus_tx` | At 19200 bit/s a host that answers at once started its reply 3.46 characters after the request. The other tests run 49 times faster, where the host's own SPI transfers hide it | Modbus serial line guide: 3.5 characters | `cross_modbus_reply_at_once` | Fixed: the sender waits 2 bits more before a frame. Measured 3.64 |
| FV-53 | `dali_controller` | Two gears that both answer 0xFF, 1.1 to 1.6 half bits apart, gave 0xFF. The program looked at the line again only 1.6 half bits after the last bit | The README: 0x200 for overlapping answers | `cross_dali_overlap_short` | Fixed: after a last 1 the stop time is watched at once |
| FV-54 | `tlc5620_dac` | A whole frame was lost when LDAC fell up to 170 ns before the last CLK edge and a LOAD pulse of 250 ns followed. The fix of FV-14 had left this case | TLC5620 data sheet: no time between LDAC and CLK, and LOAD low for 250 ns | `cross_tlc5620_load_after_ldac`, `cross_tlc5620_load_sweep`, `tools/tests/test_tlc5620_dac.py` | Fixed: every path looks at LOAD in time. The program has 99 words and not 26 |

FV-54 was larger than it looked, and took many tries. The first fix passed the new test and failed the program's oldest one. The next ones lost a clock edge or an LDAC pulse, each in a window of a few clocks. The chip tests are slow and had tried only some places. So a test now runs the program on the golden model with LDAC falling, rising or pulsing at every clock around the last CLK edge, around LOAD and in the first clock of the next frame, on all four phases of the engine ([test_tlc5620_dac.py](../tools/tests/test_tlc5620_dac.py)). The old program fails 24 of its 34 cases. The new one passes all, and a coarser sweep on the RTL agrees. Random LDAC times on whole frames then found two more windows, after a long LOAD pulse, which are fixed and in the sweep. After that, 3,028 random runs with 17,617 updates lost nothing. Another session then wrote a test from the README and its own model of the DAC, before it read the new program ([test_blind_tlc5620_chip.py](../test/test_blind_tlc5620_chip.py)): 600 frames at the shortest times, none wrong. New seeds then found one more limit, which is written down and not fixed: a pulse of 250 ns that starts in the same clock of the chip as the last fall of CLK can be missed when LOAD follows. With that limit, 2,832 more frames with 12 seeds had no fault. The random runs also set the limit of 4 us between two updates in the [README](../programs/tlc5620/README.md).

The same session changed one instruction at a time in 66 program files and looked whether the tests notice ([mutation-firmware.md](mutation-firmware.md)). They noticed 247 of 330 changes. By one reader's verdict 64 of the others change nothing that matters. 18 showed holes in the tests, and new tests close them.

## Three Faults on a Perfect Cable

On 2026-12-24 a session put the breakpoint programs on bad wires. The serial line and the USB cable had never been there ([bad wires](bad-wires.md)). The noise found nothing. The run without noise, meant as the baseline, did not end.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-55 | `usb_break` | A device with two report endpoints, asked for both in the same frame, never delivered the reports of the second. The chip was busy with the first and forgot the question | A direct cable. A keyboard with media keys can have two | `chip_usb_break_endpoint_2_last`, `chip_usb_break_endpoint_1_last`, `faults.py` | Fixed: it remembers the question and asks for that endpoint next |
| FV-56 | `usb_break` | Some of the keep-alive signals to the device were 3 bits long. In one count, 15 of 533 end-of-packet signals were | USB 2.0: an end of packet of 2 bits | The harness of `demos/usb-break` stops on it, and so does the chip test | Fixed: a bit of idle goes into the queue before it, so the line state cannot act a bit early |
| FV-57 | `usb_break` | The computer stopped asking for one endpoint while a report of it was in the chip. The other endpoint was then blocked for good. Linux stops asking when nobody has the input device open | A direct cable | `stopped_endpoint` in `faults.py` | Fixed: the report is put aside until its endpoint is asked again |

All three hid behind a detail of the tests. The random traffic always came with damaged packets, and each damage shook the timing loose, so a wait that never ends did end. The simulated device answered on the chip's own clock grid, so the bad moment for a keep-alive never came. Now the traffic also runs without damage, and the device answers at any phase.

## The Chip and the Model on the Breakpoint Programs

On 2026-12-25 the three breakpoint programs ran on the RTL and on the golden model side by side, with live traffic, stops and edits, and every output and register compared on every clock (`lockstep_i2c_break`, `lockstep_uart_break`, `lockstep_usb_break` in [test_lockstep.py](../test/lockstep/test_lockstep.py)). The two never differed. The traffic itself found one more fault.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-58 | `usb_break` | A report arrives with a damaged SYNC or packet ID while the computer already waits for something else from the device. The chip looked 28 bits for the end of the packet, and a report of 8 bytes is about 100 bits long. Then it sent the next packet while the device was still sending | 7.1.18.1: a packet starts at least 2 bit times after the end of the one before | `chip_usb_break_damaged_report`, `lockstep_usb_break` | Fixed: it waits for the end of the packet, or for 130 quiet bits |

The earlier tests damage packets too, and two of them stop when both ends drive the cable. But three things have to meet: the damage must hit one of the first 16 bits, the packet must be long, and another request must wait. The first fix only covered the packet ID. Two of 30 new seeds showed that a damaged SYNC does the same.

## A Fault That a Search Found

On 2026-12-25 a session on another account ran every state of `usb_break` between a computer and a device with two report endpoints ([formal/usb](../formal/usb/README.md)). It had written down first what must hold.

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-59 | `usb_break` | A device with two report endpoints that are polled at different rates, such as a mouse and a keyboard in one. While the busier one always had a report, the other one was never asked. When the computer took a report, the chip forgot that it owed the other endpoint a turn | A direct cable | `chip_usb_break_endpoint_1_seldom`, `chip_usb_break_endpoint_2_seldom`, [endpoints.py](../formal/usb/endpoints.py) | Fixed: the other endpoint is next also when a report was taken. The search now closes with no assumption about the other endpoint |

The tests for FV-55 asked both endpoints equally often. That is why they passed.

**Random changes to the program.** 161 random one-bit changes went into `usb_break`. The search rejects 45. It stops on 32 more, because its model does not know the changed instruction. 84 pass, and the chip tests reject 16 of these. Those do harm that the search does not claim to see, such as silence instead of a NAK. Of the last 68, 33 change a field that the instruction ignores. The other 35, most of them short delays, were read or tested, and no harm was found.

Three of the 16 passed every older test. They needed a bit that the sender forgot to stuff, a wrong PID on a long report, and a SETUP that comes while the device says NAK. `cross_usb_break_bad_reports` and `cross_usb_break_setup_at_nak` now catch them. The program was right in all three.

## Ten Older Programs Against Their Documents

On 2026-12-26 a session in the cloud opened a public document for ten programs whose READMEs said that none had been opened: `ax25`, `dali`, `i2s`, `mdio`, `modbus`, `morse`, `pocsag`, `sae_j1850_vpw`, `sdcard_sd` and `usb_power_delivery`. It read each program and its tests next to the document. For `i2s` no document could be opened. The links and sections are in the READMEs and in [standards.md](standards.md).

| # | Program | What happened | Against | Test | State |
|---|---|---|---|---|---|
| FV-60 | `usb_pd` | When the edge that ends the last bit goes up, the line was high for half a bit, 1.67 us, and then low | USB PD R3.0 V1.1, 5.8.1: high for one more bit, 3.33 us, then low for 1 us or more | `cross_usb_pd_end_of_frame` | Fixed |
| FV-61 | `pocsag_tx` | A page could follow directly on the last message word of the page before | ITU-R M.584-2, 1.2: at least one address or idle code word between a message and the address of the next one. 1.3.3 can be read as allowing it | `cross_pocsag_next_page_at_once` | Fixed: an idle code word comes first |

FV-60 was in both test files too. Both partners ended their own packets with half a bit, and both receivers accepted it from the chip. They now ask for one bit.

The frames that the `ax25` tests sent had both C bits 0, which marks a version before 2.0 (AX.25 2.2, 6.1.2). The host builds the addresses, so the program was not affected. The frames are now commands of version 2, and multimon-ng prints them as such. Two tests now measure limits that no README gave: how long I2S data must hold after the clock (`chip_i2s_target_leading_edge`), and how late the J1850 transceiver may be (`chip_j1850_transceiver_delay`).

## Second Tests of the Drawn Signal Formats

On 2026-12-26 a session wrote second tests for 18 of the 19 signal formats of the public draw, from their documents and before it opened the programs. FV-62 to FV-74 are in [draw/second-tests.md](draw/second-tests.md). Seven of them are faults in a program: FV-62, FV-64, FV-65, FV-67, FV-68, FV-72 and FV-74, all fixed. In FV-66, FV-69, FV-70, FV-71 and FV-73 the program was right and its text was not. FV-63 was a mistake of the test.

## The Makers' Own Documents

On 2026-12-27 a session found public copies of five documents that earlier comparisons had to do without: the HDMI 1.3 specification with its CEC supplement, the physical layer of Qi 1.3, the I2S specification of 1996, and the data sheets of Philips (RC-5) and NEC for their remote control chips. It compared programs, READMEs and tests with them ([standards.md](standards.md)). `cec`, `qi`, `i2s` and `ir_rc5` had no fault. `ir_nec` had one.

| Nr | Program | What happened | Source | Test | State |
|---|---|---|---|---|---|
| FV-75 | `nec_rx` | A frame with more than 32 bits was reported as a good one, made of its first 32 bits. Some remotes send 42 or 48 bits after the same leader | NEC uPD6121 data sheet U10114EJ6V0DS00, section 2, caution 2: check that no signal follows as a 33rd bit | `cross_nec_rx_too_long` | Fixed: 4 T of silence after the stop mark, or a timing error |

The same test file plays a transmitter with a 400 and a 500 kHz resonator, the range that the sheet allows. The receiver had read both before the fix too.

## Recordings of Real Devices

On 2026-12-27 a session played recordings of real devices into the chip and compared what the programs heard with what sigrok reads in the same recording ([recordings.md](recordings.md)). All tests so far had a partner that was written from a document. Real devices were less tidy, and six programs failed.

| Nr | Program | What happened | Source | Test | State |
|---|---|---|---|---|---|
| FV-76 | `usb_pd` | About a quarter of the messages in nine recordings were not heard. The first half bit of a real packet is up to 0.7 us too long, and the lane then kept the wrong phase for the whole packet | Recordings of a phone charger, a laptop charger and adapters. The partner of the tests had a perfect first bit | `cross_usb_pd_long_first_bit` | Fixed: the lane finds its phase again after two half bits without an edge |
| FV-77 | `qi_rx` | 28 of 42 packets in two recordings were not heard. The first edge of a packet can be missing, and one sender's half bits last up to 348 us instead of 250 us | Recordings of a Nexus 5 and of an add-on receiver for a Samsung phone | `cross_qi_receive_first_edge_lost`, `cross_qi_receive_long_halves` | Fixed: a preamble may begin in the middle of a 1, and the level is read at 0.76 bits |
| FV-78 | `dmx512_rx` | 1,589 of 1,845 bytes from a lighting desk were not heard. Its mark after break lasts 4 us, and the program wanted 5 | The first DMX512 of 1986 allowed 4 us. [Since 1990 it is 8 us](https://support.enttec.com/dmx/dmx-basics/a-short-history-of-dmx512) | `cross_dmx512_rx_old_mark` | Fixed |
| FV-79 | `sig_analyser` | With START and STOP on one wire the gate closed after one clock, so every signature was wrong. The program took STOP as a level, and it is an edge | [HP Application Note 222-2](https://www.hpmemoryproject.org/an/pdf/an_222.pdf), page 4: START and STOP "can be physically tied together". Recordings from an HP instrument, where they are | `cross_signature_one_wire` | Fixed: the gate closes at the next rise of STOP |
| FV-80 | `ook_rx` | Wrong bits from a rain sensor. Its radio receiver makes highs of 340 us and lows of 620 us, where 488 is right. The program found each edge up to 2/16 bit late, and that used up the margin | Recording of an Oregon Scientific PCR800 | `cross_ook_receive_uneven` | Fixed: an edge is found within 1/16 bit, and the sample is in the middle of what is left |
| FV-81 | `i2c_target`, `eeprom24xx` | The bus hung when a controller ended a read with an acknowledge and then STOP. The program looked for STOP in writes only, so it went on with the next byte and held SCL or SDA low | UM10204 asks the controller for a NACK there. Recordings of a USB thermometer and of two USB devices that read their memory at power-up do not send one | `chip_i2c_target_read_without_nack`, `cross_eeprom24xx_read_without_nack` | Fixed: both see STOP and START in every bit of a read in which SDA is high |

The recordings were also played with edges that are a little off ([recordings.md](recordings.md#with-edges-that-are-a-little-off)). That showed two receivers with less margin than they should have:

| Nr | Program | What happened | Source | Test | State |
|---|---|---|---|---|---|
| FV-82 | `nec_rx` | A mark shorter than 0.65 T was a timing error, and so was a space shorter than 0.5 T. The comments in the program say a third of T for both. The marks of a real remote control are 0.83 T | Recording of a universal remote control, with its marks 112 us shorter | `cross_nec_rx_short_marks` | Fixed: it looks 0.4 T after the start of a mark, and 0.3 T after the start of a space |
| FV-83 | `em4100_reader` | A tag was not read if the receiver in front makes one level much longer than the other. The program looked 320 us after the middle of a bit, and the best place is 384 us. The levels of a real card reader last up to 330 us instead of 256 us | Recordings of an RDM630 card reader, with edges moved by 50 us | `cross_em4100_reader_uneven` | Fixed: it looks in the middle, at 0.75 bits |

## A Real Wire

On 2026-12-28 the chip ran in real FPGA boards, with the drivers of Linux at the other end of real wires ([fpga/acorn](../fpga/acorn/README.md)). The first runs showed a fault that no simulation had, because there every line rises at once:

| Nr | Program | What happened | Source | Test | State |
|---|---|---|---|---|---|
| FV-84 | `i2c_target` | A read whose first bit is 1 came back as 0xFF. The program holds SCL low until its host has the byte. Then it let SCL go 0.13 us after SDA. On the board SDA has a weak pull-up and was still rising when SCL was high, and the program took that for a STOP. I2C asks for 1.25 us here (UM10204, table 10) | Linux's `lm75` and `pca953x` drivers on an FPGA board. With the two wires swapped, SDA had the strong pull-up and all 16 reads were right | `chip_i2c_target_slow_data_line` | Fixed: the first bit is there 1.4 us before SCL |

## Slow Wires

FV-84 is one of a class, so every program with a pull-up line ran its tests again with lines that rise late ([slow wires](slow-wires.md)). All six passed all their tests before, because there a line rises at once. How late a line may be is in that page, with the source or with the words that there is none.

| Nr | Program | What happened | Source | Test | State |
|---|---|---|---|---|---|
| FV-85 | `i2c_break` | At 400 kHz the chip let SDA go 0.3 us before SCL, or both together after an acknowledge. With a slow SDA and a fast SCL, SDA rose after SCL. A controller takes that for a STOP, or finds SDA low before a repeated START | UM10204: a rise of 300 ns, and data 100 ns before SCL | `cross_i2c_break_slow_data_line`, `chip_i2c_break_random` with SDA late | Fixed: SDA goes 0.6 us before SCL |
| FV-86 | `lin_node`, commander | The delimiter after the break was exactly 1 bit, so with a slow rise it was 0.91 bits | LIN 2.2A: at least 1 bit | `cross_lin_commander_next_header` with a late line | Fixed: 1.13 bits |
| FV-87 | `cec_rx` | It refused a start bit that was right, because the slow rise made its low 0.14 ms longer. And its own acknowledge was over the 1.7 ms that are allowed for a 0 | HDMI 1.3a, CEC: a rise of 250 us, low of the start bit 3.5 to 3.9 ms, low of a 0 1.3 to 1.7 ms | `chip_cec_follower` and `cross_cec_follower` with a late line | Fixed: 0.2 ms more for the start bit, 0.15 ms less for the acknowledge |
| FV-88 | `am230x_sensor` | A 1 was high for 70 us less the rise, 67.5 us with a bus of 400 pF and 4.7 kOhm | AM2302 data sheet: 68 to 75 us. For the rise no limit was found | `chip_am230x_sensor` with a late line | Fixed: 72 us |
| FV-89 | `ps2_device` | CLK was high for 30.0 us less the rise, 27.7 us on such a bus | PS/2: 30 to 50 us. For the rise no limit was found | `chip_indep_ps2_clock` with a late line | Fixed: 33.8 us, so the clock is 15.7 kHz in place of 16.7 |
| FV-90 | `sle44xx_reader` | At a stop I/O was high for 2.4 us before CLK fell | SLE 4442 data sheet, t3: at least 4 us. For the rise no limit was found | `chip_sle44xx_session` with a late line | Fixed: 7.5 us less the rise |

`python3 test/slow/run.py --faults` runs each test on the program as it was and on the one of today. `--fixed` is the short form, in `scripts/check.sh`.

## A Late Host

Since 2027-01-01 [formal/ontime](../formal/ontime/README.md#what-it-found) says for each program who can make it late. The runs for that showed one fault that needs no late host:

| Nr | Program | What happened | Source | Test | State |
|---|---|---|---|---|---|
| FV-91 | `maple_rx` | A frame that reached the end of the ring of 64 words went on behind it. The address turned round at the start of a frame only. What the host had put behind the ring was written over, and the host read old words at the start of the ring. No test came to the end: the frames of the second one fill 38 words of each ring, and its comment said "more than a ring" | The comment of the program: a ring of 64 words. The byte for the length of a frame allows 255 words of data, which is 129 words for one engine | `chip_maple_ring_end` | Fixed: the address turns round after each word |

Before the repair the new test found 8 words behind the ring that had changed, after it none. It was written by the session that made the repair.

There are also 26 places where a program does harm in silence when the host is late. They are not repaired and have no FV number. The README of each program says what the host has to do, and by when.

**The count.** With FV-01 to FV-61, seven of the second tests, FV-75 to FV-90 and FV-91 that makes 85 faults. 83 are fixed, and FV-03 and FV-11 stay as documented limits. Neither the five wrong texts of the second tests nor the 26 places are in that number.

## What This Does Not Show

- Both sessions are the same kind of model. They can still read a standard the same wrong way. FV-05 nearly was such a case.
- RTL only. The new tests are skipped at gate level because of their length.
- Noise and spikes were tried on the breakpoint programs ([bad wires](bad-wires.md)), pulses in FV-03, and little beyond that. The chip has heard [recordings](recordings.md) of real devices, and it has met [a real flash memory and a real Ethernet part](real-hardware.md), and no more.
- Every program in `programs/` from before the opening of the sealed list and all 37 sealed ones have a second test. So do the firmware of the USB demo and the three breakpoint programs. The session that wrote `uart_break` also gave that one and `i2c_break` a random test with a predictor. It passes with three seeds and fails on six programs damaged on purpose, one of them only in a directed test. That finds slips, but not a misread standard.

## Run It

```bash
cd test
make COCOTB_TEST_MODULES=test_indep_can_chip                  # the short set, seed 1
INDEP_SEED=7 INDEP_SCALE=20 make COCOTB_TEST_MODULES=test_indep_can_chip
```

`INDEP_SCALE` multiplies the case counts. The default is 0.2. From 1 up, the tests that the short set skips run too. Each test prints its seed and scale.
