# Firmware Verification by a Second Session

The session that wrote each protocol program also wrote the model of the device on the other side. One wrong reading of a standard could then sit in both and never show. So a second session wrote a second set of tests, from the standards and the program READMEs. It did not open the firmware, the RTL or the first tests. What it read is in [ai-log.md](ai-log.md), Notes on independence.

It found 11 problems. The first session then fixed 9 of them; FV-03 and FV-11 stay as documented limits. Three broke a CAN rule on a shared bus, one broke an ARP rule, three make a receiver weaker than it should be (one CAN, two USB), and four were small timing or line deviations. Most of what was tried passed.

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

## What This Does Not Show

- Both sessions are the same kind of model. They can still read a standard the same wrong way. FV-05 nearly was such a case.
- RTL only. The new tests are skipped at gate level because of their length.
- No jitter, noise or analog behavior beyond the pulses in FV-03, and no real devices.
- Every program in `programs/` now has a second test. The firmware of the USB demo (`demos/usb/firmware/`) has none; there Linux is the judge.

## Run It

```bash
cd test
make COCOTB_TEST_MODULES=test_indep_can_chip                  # the short set, seed 1
INDEP_SEED=7 INDEP_SCALE=20 make COCOTB_TEST_MODULES=test_indep_can_chip
```

`INDEP_SCALE` multiplies the case counts. The default is 0.2. From 1 up, the tests that the short set skips run too. Each test prints its seed and scale.
