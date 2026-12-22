# Firmware Verification by a Second Session

The session that wrote each protocol program also wrote the model of the device on the other side. One wrong reading of a standard could then sit in both and never show. So a second session wrote a second set of tests, from the standards and the program READMEs. It did not open the firmware, the RTL or the first tests. What it read is in [ai-log.md](ai-log.md), Notes on independence.

It found 7 problems. The first session then fixed 6 of them; FV-03 stays as a documented limit. Two broke a CAN rule on a shared bus, one broke an ARP rule, one makes the CAN receiver weaker than it should be, and three were small timing or line deviations. Most of what was tried passed.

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

FV-01 depends on where the program is in its loop. After a frame of another node, 9, 11 and 13 dominant bits did it and 10, 12, 14, 16, 20 and 24 did not. After the chip's own frame 9, 10 and 11 all did.

## What Was Tried

Two simulators ran the same tests on the committed Verilog, through the pins only. Icarus runs the short set in `scripts/check.sh`, and ran every test once at scale 1. Verilator 5.054 ran the long sweeps, about ten times faster. The counts are from the long sweeps. Every case is random and comes from the seed.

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

Where an outside judge exists it reads the same pins. sigrok's `can` decoder read 958 of 1,500 of the frames the chip sent. It cannot judge remote frames and a DLC above 8. scapy computed the checksums of the ping answers again, for 400 requests. It showed one difference that is not an error: when the ICMP sum of an answer is zero, the chip sends 0xFFFF and a new sum gives 0. A receiver that sums the packet accepts both (RFC 1624 section 3).

## README Gaps

A program had to be set up from its README. Where that was not enough, or where the measured behavior was not written down, the README now says so.

- `can`: RXD and TXD must be separate nets; the ACK route; what the RX words mean; what happens when the host does not read.
- `swd`, `jtag`, `ps2`: the engine settings were missing. `swd` also needs idle clocks from the host after a transfer.
- `10base_t`: a frame that fills its buffer exactly is called too long.
- `ping`: lengths and ICMP codes that are answered or not; the checksum 0xFFFF.
- `i2c_target`: the void message.

## Mistakes of These Tests

The new tests were wrong more often than the firmware. Each disagreement was checked against the standard before it was called a finding. Some examples:

- RXD and TXD were one wire at first, so the chip never lost a contest.
- Two nodes sent the same ID, which CAN forbids.
- The ARP judge took the address from the Ethernet header, the same mistake as in the firmware. Checking it against RFC 826 is what showed FV-05.
- Verilator reads unwritten SRAM as 0. Icarus reads it as X, and showed that the CAN host model read words the chip had not written.

## What This Does Not Show

- Both sessions are the same kind of model. They can still read a standard the same wrong way. FV-05 nearly was such a case.
- RTL only. The new tests are skipped at gate level because of their length.
- No jitter, noise or analog behavior beyond the pulses in FV-03, and no real devices.
- Programs that were not in the task have no second test: `uart_*`, `lane_uart`, `spi_controller`, `usb_ls`, `ws2812`, `capture_replay` and `can_tx`.

## Run It

```bash
cd test
make COCOTB_TEST_MODULES=test_indep_can_chip                  # the short set, seed 1
INDEP_SEED=7 INDEP_SCALE=20 make COCOTB_TEST_MODULES=test_indep_can_chip
```

`INDEP_SCALE` multiplies the case counts. The default is 0.2. From 1 up, the tests that the short set skips run too. Each test prints its seed and scale.
