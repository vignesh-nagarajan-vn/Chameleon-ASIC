# 10base_t

10BASE-T Ethernet transmit (IEEE 802.3 clause 14), written after the RTL
freeze in firmware only. Not on the sealed list; sigrok has no 10BASE-T
decoder, so the test decodes the line from the standard and scapy parses
the frame.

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

Limits: transmit only. Auto-negotiation fast link pulses are not sent, so a
link partner sees a 10BASE-T half-duplex link. The program checks its FIFO
every 100 us, so a frame starts up to 100 us after the host word. Receive
is not built: below LDIV 4.0 the DPLL moves its phase only on hard sync
(architecture.md 4, V-35), so it cannot track a 10 Mbit/s sender with a
different clock. Not tried with a real PHY.
