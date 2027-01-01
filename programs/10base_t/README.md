# 10base_t

10BASE-T Ethernet transmit and receive (IEEE 802.3 clause 14), written after
the RTL freeze in firmware only. Not on the sealed list; sigrok has no
10BASE-T decoder, so the tests use models written from the standard, zlib for
the FCS and scapy for the frame.

| Program | Engine | Lane | Words |
|---|---|---|---|
| [eth10_tx.cham](eth10_tx.cham) | 0 | 0 | 57 |
| [eth10_rx.cham](eth10_rx.cham) | 1 | 1 | 69 |

Both run at once, each on its own lane (`chip_eth10_full_duplex`).

## Transmit

Pins and configuration: lane 0, `line_p` and `line_n` routed to two output
pins (the test uses `uo_out[0]` and `uo_out[1]`), which feed the
transformer of an RJ45 port through the usual driver and resistors. LDIV
3.0, so a Manchester half bit is 50 ns at 60 MHz. `MODE` 0xC5: TX,
TX CRC, Manchester with 0 as high then low, differential. CTRL CRC width
32. Preset A is CRC-32: poly 0x04C11DB7, init and xorout 0xFFFFFFFF
(`host.lane_crc_preset('a', 32, ...)`). Engine: DIV 1, OUT_RIGHT 1, no
autopull.

Host words: any word sends the frame once. The frame is a `.word` table in
program memory (preamble, SFD and 60 bytes, first byte in bits 7:0); the
host changes it with a program memory write. `LD` feeds the lane 16 bits at
a time, because the host FIFO cannot keep up with 10 Mbit/s. The lane adds
the FCS.

Line: zero differential (`SE0`) between frames; TP_IDL of 300 ns positive
after the FCS; at least 9.6 us between frames; a 100 ns link pulse (NLP)
every 16 ms while idle.

Tested in [test_eth10_chip.py](../../test/test_eth10_chip.py): two frames
decoded from the pins (preamble and SFD, bytes, FCS by zlib's CRC-32, ARP
fields by scapy), every edge on the 50 ns grid, TP_IDL between 250 and
450 ns then zero, the gap between frames, and the first link pulse at 100 ns
and between 8 and 24 ms. Negative control: one flipped bit fails the FCS.
The link pulse test runs at RTL only (17 ms of line time).

ISA features used: `LD` from a table in program memory, lane line states in
queue order, `lane crc reset tx` and `lane crc emit`, `wait ticks`, `jmp txe`.

Limits: auto-negotiation fast link pulses are not sent, so a link partner
sees a 10BASE-T half-duplex link. The program checks its FIFO every 100 us,
so a frame starts up to 100 us after the host word. Not tried with a real PHY.

## Receive

Pins and configuration: the receive pair, through a comparator with squelch,
on one input pin that feeds lane 1 `rx_p` and engine input 0. The pin must be
low when the line is quiet. `host.eth10_rx_lane_regs()` gives the lane
registers: LDIV 2.996 (`0x2FF`), `IDLE_BITS` 0, sync pattern 0xAAAB on 16
bits (preamble and SFD), CRC-32. `MODE` 0x14A: RX, RX CRC, Manchester, sync.
Engine: DIV 1, IN_RIGHT 1, OUT_RIGHT 1, no autopush. Any lane pair or pin
works if the program's `lane sel` and the routes change with it.

Host words, one per free buffer: 15:0 first word address, 31:16 the address
after the last word (`host.eth10_rx_buffer`). A 1518-octet frame needs 380
words. The program takes a buffer when a frame arrives, so two can wait in
the FIFO.

RX FIFO, one word per frame (`host.eth10_rx_frame` decodes it): 15:0 the
address after the last full word, 18:16 the octets in the next word (4 means
the frame was longer than the buffer), 31:24 the lane status, bit 31 set when
the FCS is right. The buffer holds the frame from the destination address to
the FCS, first octet in bits 7:0. The host reads it through the program
memory window, which needs one engine that is not running.

Counters in program memory, by label: `pulses` (link pulses seen) and
`pulse_time` (`CYCLES` at the last one), `no_sfd` (activity without an SFD),
`dropped` (frames that found no free buffer). A link pulse is a high level of
up to about 200 ns with 1.6 us of silence after it. The host decides link up
or down from the count and the time.

### How it tracks the sender's clock

An earlier version of this page said receive was not possible, because below
LDIV 4.0 only hard sync moves the DPLL phase. That is true, but with
`IDLE_BITS` 0 every edge is a hard sync (architecture.md 4.5). Manchester has
an edge in every bit, so no phase error builds up, whatever the frame length.

What remains is telling a 50 ns pulse from a 100 ns one with a 16.7 ns clock.
At LDIV 2.996 the lane samples 1, 4 and 7 clocks after an edge. A gap of 2 to
4 clocks gives one sample, a half bit. A gap of 5 or more gives two, and the
decoder drops an extra equal sample. At LDIV 3.0 the first sample comes 2
clocks after the edge, so a gap of 2 clocks gives none and the frame is lost.

A gap of `T` clocks is seen as `T` rounded down or up. A half bit is 3
clocks, so it is read right in every phase while `T` is between 2 and 4. That
allows one clock (16.7 ns) of error per gap, or 8.33 ns on each of its two
edges.

The FCS check needs no exact timing at the end of the frame. The fall at the
end of TP_IDL decodes as one more 0 bit, so the lane compares the CRC with
the CRC-32 residue fed one 0 bit (`host.ETH10_RX_RESIDUE`).

### Measured

All numbers are from [eth10-rx-margin.md](../../docs/eth10-rx-margin.md),
made by `python scripts/eth10_margin.py` on the committed Verilog, driven at
its pins. It takes about two minutes on 4 cores.

- 800 of 800 frames of 1515 to 1518 octets received at +/-100 ppm with every
  edge moved by 8 ns one way or the other.
- 20 of 20 at each of -200, -100, 0, 100 and 200 ppm with +/-8.3 ns. At
  +/-9 ns, 0 of 20 at each offset but 0 ppm.
- Without jitter, 20 of 20 at sender offsets from -25% to +20%. So the clock
  offset is not the limit. Jitter is.
- For frames of any length and content, up to 8.328 ns at +/-100 ppm is
  [proved](../../formal/timing/README.md) on the golden lane model.
- No other lane setting does better: of 1932 settings tried on the golden
  lane model, none receives at +/-9 ns.

### Limits

- **Not a compliant receiver.** Clause 14.3.1.3.1 asks for +/-13.5 ns of edge
  jitter ([UNH test suite](https://www.iol.unh.edu/sites/default/files/testsuites/ethernet/CL14_MAU/MAU_Test_Suite_v5.2.pdf)).
  This one takes +/-8.3 ns. At +/-13.5 ns a 50 ns pulse can be 77 ns long and
  a 100 ns pulse 73 ns, so a receiver that judges each pulse alone cannot
  meet the figure at any clock rate. One that averages over many edges could.
  The lane's DPLL has no such mode below LDIV 4.0.
- The jitter above is a model with independent edges. Unequal rise and fall
  times, noise and a real cable are not measured. Not tried with a real PHY.
- The host SPI is slower than the line. Two 1518-octet frames can arrive back
  to back; then the host needs about 2.5 ms to read each.
- A frame without an SFD is not delivered, with one exception: if its data
  starts with the bits 1, 1 after the preamble, that is an SFD on the line.
  It then arrives as an FCS error.
- Extra bits after the last whole octet (dribble bits) make the FCS fail.
- No address filter: the host sees every frame.
- A frame that fills its buffer exactly is reported as longer than the buffer,
  although all of it is there. Make a buffer one word larger than the frame.

### Tested

In [test_eth10_rx_chip.py](../../test/test_eth10_rx_chip.py), through the
pins, with the sender model [eth10_partner.py](../../test/eth10_partner.py):
an ARP reply parsed by scapy; lengths 64, 65, 67 and 1518, in pairs 9.6 us
apart; both programs at once; a buffer that is too small and no buffer; link
pulses; a short margin grid. Negative controls: a flipped bit is reported as
an FCS error, a frame without an SFD is not delivered, and +/-13.5 ns of
jitter loses the frames. Only the ARP test is enabled at gate level; the others
are skipped there because they are too slow. It has not been run at gate
level yet. The same program runs on the golden model in
[test_eth10_rx.py](../../tools/tests/test_eth10_rx.py), with length 66 too.

ISA features used: `wait ... timeout`, `pull noblock` with `jmp osre`, `ST`
with increment, `st cycles`, `in lane`, the lane's sync pattern and RX CRC.

**What the host has to do, and by when.** Read the report of a frame before the second
frame after it ends. For the shortest frames (64 octets, 9.6 us apart) that is 134 us
after the report, and for frames of 1518 octets 2.5 ms. If two reports wait, the program
stands still with the third. Frames that pass meanwhile are lost, also if a buffer is
free, and `dropped` does not count them. So `dropped` = 0 does not say that no frame was
lost. Found by [formal/ontime](../../formal/ontime/README.md#what-it-found).
