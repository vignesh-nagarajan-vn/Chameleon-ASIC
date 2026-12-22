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
  SOF 182 to 218 us), a wrong CRC, a break, and a late host.

The negative control cuts one symbol short and checks the changed bit, the CRC
and the timing check. The nominal rate was not simulated.

ISA features used: timed waits, autopush, `LD` and `ST`, event flags, and the
CRC in the ALU between two edges.

Limits: no in-frame response, sent or reported. On the golden model the
receiver takes 20 to 90 us as short and 98 to 162 us as long; between 91 and
97 us it may read either. The host must keep up with 768 us for each byte.

Source: general knowledge of SAE J1850 (symbol times, CRC, arbitration). The
standard was not opened in this session. The sigrok decoder was read for its
channels and output, and its receive windows agree with the limits used here.
