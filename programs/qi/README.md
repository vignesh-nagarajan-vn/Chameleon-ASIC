# qi

WPC Qi packets from the power receiver to the power transmitter, both sides.
Sealed list #3; decoder `qi`.

| Program | Role | Pins | Tick | `DIV` |
|---|---|---|---|---|
| `qi_tx` | sends packets | pin 0, output and input 0 of one bidirectional pin | 25 us | 375 slots, `0x17700` |
| `qi_rx` | receives packets | input 0: demodulated signal | 6.25 us | 93.75 slots, `0x5DC0` |

Other settings are at their reset values. The line code is 2 kbit/s
differential bi-phase: one transition per bit, a second one in the middle of
a 1. The sender inverts the level it reads back from its own pin.

**TX words**, one per byte: bit 0 start (0), 8:1 data, 9 odd parity, 10 stop
(1), 11 set on the last byte. Example: byte `0x01` is `0x402`. The program adds
15 preamble bits before a packet and 7 ms of silence after it. The host adds
the checksum, the XOR of header and message.

**RX words**: 7:0 data, 8 parity, 9 stop bit for each byte, then `0x400` when
the packet has ended, complete or cut off. The host checks parity and
checksum.

Tested in [test_qi_chip.py](../../test/test_qi_chip.py): two queued packets
read by sigrok and by the receiving engine; another sender 4% fast and 4%
slow with jitter, both idle levels, and a packet cut off after its header. The
negative control changes one data bit. The tests run 46.875 times faster than
real time.

The roles are named after the data: a Qi power receiver sends, a power
transmitter receives.

Tested a second time by a session that had not read the programs, in
[test_cross_qi_chip.py](../../test/test_cross_qi_chip.py): preambles of 11 to 25
bits, a duty cycle of 45 to 55 %, a wrong parity and stop bit, and noise and cut
packets before a good one. It found one bit of the sender 5 % too long (FV-23,
fixed).

Recordings of a Nexus 5 and of an add-on receiver for a Samsung phone were
played into `qi_rx` at the real rate ([recordings](../../docs/recordings.md)).
It read 14 of their 42 packets. The first edge of a packet can be missing, and
the add-on sends half bits of up to 348 us instead of 250 us (FV-77, fixed:
`cross_qi_receive_first_edge_lost` and `cross_qi_receive_long_halves`). The program now looks at the level 0.76 bits
after the start of a bit, and takes a preamble that begins in the middle of a 1.

ISA features used: `wait pattern` to see a change in either direction, `OSR`
as a third counter, `ret t`.

Limits: only the logic signal, not the load modulation. The chip tests do not
run at the real rate. The recordings do, and one packet of `qi_tx` did
([real rate](../../docs/real-rate.md)).

Sources: the program was written without the WPC specification. Its physical
layer was compared afterwards ([standards](../../docs/standards.md), number 3).
The line code and the packet layout come from search extracts of patents that describe the Qi interface, parity, preamble length and checksum from the sigrok decoder and
from general knowledge of Qi 1.x. TI SLUA635A was read, but has no bit timing.
