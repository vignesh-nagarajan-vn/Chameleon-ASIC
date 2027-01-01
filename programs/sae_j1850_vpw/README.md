# sae_j1850_vpw

SAE J1850 VPW, 10.4 kbit/s variable pulse width, a node with separate send and
receive programs. Sealed list #30; decoder `sae_j1850_vpw`.

- `sae_j1850_vpw_tx` waits for 300 us of passive bus, sends SOF and the bytes,
  and adds the CRC. It reads the bus back. When another node wins, it lets go,
  drops the rest of the frame and says so.
- `sae_j1850_vpw_rx` receives every frame on the bus, its own too, and checks
  the CRC.

Pins: the transmitter drives engine pin 0, 1 = active. Both programs read the
bus on engine input 0. An outside transceiver makes the 7 V bus level.

Configuration: one tick is 2 us, `DIV` 0x1E00. The transmitter has `OUT_RIGHT`
0. The receiver has `IN_RIGHT` 0, `AUTOPUSH` 1 and `PUSH_BITS` 8.

Host words to the transmitter: one for each byte, the byte in bits 31:24 and
bit 0 set on the last one. The CRC is not among them. Example: `68 6A F1 01 00`
is `0x68000000`, `0x6A000000`, `0xF1000000`, `0x01000000`, `0x00000001`. After
each frame the transmitter pushes 1 (sent), 0 (lost, send it again) or 2 (the
host was late with a byte).

The receiver pushes one word for each byte, the CRC included, then 0x101 (good
CRC), 0x100 (bad CRC) or 0x102 (active for too long, a break).

Tested: at 15 times the nominal rate, with the divider and the sample rate of
the decoder scaled together, in
[test_sae_j1850_vpw_chip.py](../../test/test_sae_j1850_vpw_chip.py):

- frames of 2 to 7 bytes queued together, with every symbol within 3 us of
  nominal and 300 us or more between frames;
- the same recording read by sigrok as 1X and as 4X (41.6 kbit/s);
- arbitration lost on a passive and on an active symbol, against a node with a
  clock 2 % fast or slow, whose frame stays whole, then the frame sent again;
- the receiver at both ends of the transmit range (49 to 79 us, 112 to 145 us,
  SOF 182 to 218 us), a wrong CRC, a break, and a late host;
- the bus read back 22 us late, as behind a transceiver.

The negative control cuts one symbol short and checks the changed bit, the CRC
and the timing check. One request also ran
[at the real rate](../../docs/real-rate.md), outside the chip tests.

ISA features used: timed waits, autopush, `LD` and `ST`, event flags, and the
CRC in the ALU between two edges.

Limits: no in-frame response, sent or reported. On the golden model the
receiver takes 20 to 90 us as short and 98 to 162 us as long; between 91 and
97 us it may read either. The S12BDLC manual has 32 to 95 us and 96 to 163 us,
each with 1 us of doubt. The host must keep up with 512 us for a byte such as
0x55. The mean is 768 us. The way through the transceiver and back may take up to
22 us. With 26 us the transmitter takes its own edge for another node's and
reports a lost frame. When another node starts after 240 to 300 us of quiet, the
transmitter waits for the next gap and does not join the arbitration, as the
manual says it should.

Source: SAE J1850 is not free and could not be opened. The [Motorola S12BDLC
manual](https://www.cse.chalmers.se/~svenk/mikrodatorsystem/HC12/reference_manuals/S12BDLCV1.pdf),
a controller for this bus, was: tables 3-4, 4-1 and 4-3 (transceiver delay,
symbol times) and section 4.1.3 (symbols, arbitration, break). Opened and
compared with the program and the tests on 2026-12-26. The symbol times of the
transmitter are its nominal ones. The differences are in the limits above. The
programs were first written from general knowledge.

**What the host has to do, and by when.** Every byte has to be in the FIFO before the
byte in front of it has been sent, 512 us or more after that one was taken. If one is
late, the transmitter cuts the frame off and answers 2, but it does not drop the rest,
as it does after an answer 0. Bytes that the host writes later go out as a frame of
their own, with a right CRC and an answer 1. So write a whole frame without a pause.
After an answer 2 write no more of its bytes, and begin again with the first one. If
some were written already, restart the engine and clear its FIFO first. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
