# USB Full Speed on the Frozen Chip

An experiment in simulation, not a supported protocol. The chip speaks USB low speed (1.5 Mbit/s). [PLAN.md](../../docs/PLAN.md) called receiving at full speed (12 Mbit/s) "marginal" before this experiment, because a bit is only 5 clocks. This folder tries it with programs only. `git diff rtl-freeze-2 -- hw src` stays empty. Nothing here counts in the numbers of the project.

## What was found

**In simulation, the frozen chip receives at full speed, sends at full speed, and answers in time.** With a new program it is a full-speed keyboard that a simulated host enumerates and reads keys from.

| Question | Result |
| --- | --- |
| Does it receive with the jitter that a receiver has to accept? | Yes: 0 of 25,000 good packets lost, 0 of 4,000 damaged packets believed |
| How much more jitter does it take? | 1.5 and 1.75 times: 0 of 2,000 lost each. Twice: 491 of 2,000 lost |
| Does it answer in time? | 254,434 answers, 2.4 to 6.2 bits after the packet. The limit used is 2 to 6.5 bits |
| Is it a device? | 1,600 of 1,600 sessions with a simulated host pass, with 30 disturbances in each |
| Does a decoder made by others read it? | sigrok reads 27,132 packets of 133 enumerations, none different |
| What does it cost? | 3 of 4 engines, both lanes, 649 of 1,024 words, and 4 pins. At low speed the keyboard needs 397 words |

Receiving passed in its fourth run. The first three failed, each by 1 to 4 packets, and each showed a real fault in the program. They are described below.

**Why it works.** Three settings and tricks make 5 clocks enough:

- `IDLE_BITS` 0 lets every edge set the bit clock again, and `LDIV` 4FF (4.996 clocks) puts the sample 2 clocks after the edge, in the middle of the bit. With 5.0 it comes 3 clocks after, and packets get lost.
- `mov pc, lane` jumps to the lane's status byte. A new byte, the CRC and the end of the packet are sorted in one instruction. There are 10 instructions for each byte.
- The CRC starts before the packet, from a value that becomes FFFF after the PID that is due. A token is compared with 16 known bits, CRC5 included. The SYNC of an answer goes out before the program knows what the answer is.

## What this does not show

- **It is all simulation.** No board, no cable, no real USB host. The bench is digital: slow edges, noise and reflections are not in it, nor is the risk that an input flop takes long to settle. Jitter is there only as moved edges.
- **The time to answer is tight.** The slowest answers, up to 6.2 bits, are those of endpoint 1, which leaves 0.3 bits (25 ns) for a transceiver and its wires. The limits of 2 and 6.5 bits are from memory: the USB specification could not be opened from this session. Check them first.
- **It needs parts outside the chip.** The levels of USB and its 1.5 kOhm pull-up on D+ are not in the chip. D+ and D- each go to two pins.
- **Little room is left.** One engine and 375 words of the memory are free, minus the 28 that hold data. The other lane features are taken, so another protocol at the same time is limited to what one engine can do alone.
- **The device is small.** Endpoints carry 8 bytes. It takes no DATA0 in an OUT, does not compare the two halves of a PID, and would accept an OUT that is 1 or 2 bytes too long. A host does not send those.
- **An end of 82 ns** was tested with 20 idle bits after it, not with a packet close behind.
- **Linux did not see it.** The low-speed keyboard is bound by Linux in `demos/usb`. That was not tried here.
- **High speed (480 Mbit/s) stays impossible:** a bit is an eighth of a clock.

The next step would be a board: the design ran at 60 MHz on real FPGA boards, and a full-speed host with a USB transceiver in front of it would settle most of the points above.

## Run it

```bash
python3 exam.py 4000
```

```bash
python3 dev.py 10000 400
```

About two minutes each on 4 cores. They need Verilator and `pysigrok`.

| File | What it is |
| --- | --- |
| `usb_fs_rx.cham`, `rx.py`, `exam.py` | The receiver, its driver and its run |
| `usb_fs_dev.cham`, `dev.py` | The keyboard, the host and its run |
| `bench.py`, `harness.cpp` | The line with jitter, and the chip in Verilator, at its pins |
| `results-*.json` | Results of each run, the failed ones too |

## The receiver: rules and runs

Written and pushed before the run. Seeds from 1000 on, which nobody used before. Each packet is a random token, data packet with 0 to 64 bytes, or handshake, at a random time against the chip's clock.

**The line.** Every edge moves by 4.5 ns, to one side or the other at random. Edges from J to K also come 4.75 ns late and those back 4.75 ns early. So the time between two neighboring edges is wrong by up to 18.5 ns, and between two edges of the same kind by up to 9 ns. These are the limits that a full-speed receiver has to accept, as chip data sheets give them ([NXP LPC1769 and its family](https://datasheetq.com/pdf-html/449602/Philips/51page/LPC1767.html?lang=en), which also gives the 82 ns below). D- changes up to 14 ns before or after D+. The USB specification itself could not be opened from this session.

- **R1.** 21,000 good packets at this limit, a third of them each from a sender that is 0.25% slow, right, and 0.25% fast. And 4,000 packets whose SE0 at the end lasts only 82 ns. It passes if every byte is right, every data packet is called good, and nothing else comes out: 0 failures.
- **R2.** 4,000 data packets with one wrong bit, each followed by a good packet. It passes if no wrong packet is called good and no good one is lost.
- **R3.** The control. The same with `LDIV` 5.0, the plain setting. It has to fail, or the test does not see anything.
- **R4 and R5.** Reported without a limit: more jitter, and how close two packets may follow each other.

**The first run failed.** 3 of the 25,000 packets of R1 and one good packet of R2 were lost ([results-rx-first.json](results-rx-first.json)). No wrong packet was called good. The cause was in the program. Data that begins with four bytes FF has a right CRC after them, and there D+ and D- changed a little apart, which looks like the end of a packet for one clock. Pairs also failed, because the program took too long to sort the packets by kind. Both are repaired.

**The second run** has seeds from 2000 on, the same rules, and two stricter ones, pushed before it too:

- **R5** now has to pass: nothing is lost with 2 or more bits between two packets.
- **R6.** 2,000 more data packets with FF only, or with FF and 00, at the limit. 0 failures.

**The second run** passed R1, R2 and R6, and lost 1 of the 2,500 pairs of R5, so it failed too ([results-rx-second.json](results-rx-second.json)). D+ and D- changed a little apart just before the last stuff bit, and the program looked away when the real end came. With packets made for this case, 158 of 5,600 pairs were lost before the repair and none of the same pairs after it.

**The third run** has seeds from 3000 on and the same rules, with one more: **R7**, 1,400 pairs 2 bits apart, the first packet with a stuff bit at its end, 0 lost.

**The third run** passed all but R6, where 1 of 2,000 packets was lost, so it failed ([results-rx-third.json](results-rx-third.json)). It was the false end again, with such a clock at two edges 5 clocks apart. This matters more than its number says: a packet cut short at a place where the CRC is right would be taken as good. Packets made for this case failed in 63 of 6,000 pairs. More looks at the lane did not repair it, because one engine looks every 4 clocks and a real end can last 9. The repair needs two more pins: the board wires D+ and D- to a second pair of pins, whose glitch filter delays them by 2 clocks. One instruction then sees the line now and 2 clocks ago.

**The fourth run** has seeds from 4000 on and the same rules, with one more: **R8**, 4,000 pairs 2 bits apart, where the first packet has a right CRC somewhere in its middle, and many edges after it. 0 lost.

**The fourth run passed every rule** ([results-rx-fourth.json](results-rx-fourth.json)): 0 of 25,000 good packets lost, 0 of 4,000 damaged ones believed or good ones after them lost, 0 of 2,500 pairs, 0 of 2,000 packets of FF, 0 of 1,400 pairs with a stuff bit last, and 0 of 4,000 pairs with a right CRC in the middle. The control lost 194 of 2,000. With 1.5 and 1.75 times the jitter of the limit nothing was lost in 2,000 packets each, with twice the jitter 491. A first start of this run stopped at a wrong name in `exam.py` before it sent a packet.

## The device

`usb_fs_dev.cham` is a USB keyboard at full speed. Its descriptors and its decoder of requests come from the low-speed keyboard in `demos/usb`. `dev.py` is the host: the one of `demos/usb/usbsim`, which knows no code of the chip, on the line with jitter of `bench.py`. The chip is the Verilog of the frozen design, and only its pins are used.

One session is: a bus reset, the enumeration with an address from 1 to 127, a report descriptor, three key presses and releases, 30 disturbances and a second bus reset. A disturbance is a token, a SETUP or a data packet with one wrong bit, a packet for another device with up to 64 bytes, a SOF, or a lost ACK. The chip has to stay silent where a device has to, and to answer the next good packet at once: the host does not try a SETUP or a data packet twice.

### Rules, written before the run that counts

Seeds from 10000 on, `python3 dev.py 10000 400`. Seeds below 1000 were used while the program was made.

- **D1.** 400 sessions on a clean line, and 400 each at the limit of the jitter with a host that is 0.25% slow, exact and 0.25% fast. All pass.
- **D2.** Every answer starts 2 to 6.5 bits after the end of the packet, measured at the pins in steps of a clock, 0.2 bits.
- **D3.** Every bit that the chip sends lasts exactly 5 clocks, and the host reads each packet. The bench stops if both sides drive the line.
- **D4.** sigrok reads 133 other enumerations at full speed, and finds the same packets in the same order.
- **D5.** Control: with `LDIV` 5.0, 40 sessions at the limit do not all pass.
- **Not a rule:** 133 sessions with 1.5 times the jitter, to see the margin.

### Result

**All rules passed in the first run** ([results-dev.json](results-dev.json)). 1,600 of 1,600 sessions pass, with 512,640 packets of the host and 254,434 answers. 33,634 times the chip was silent as it should be. The answers took 2.4 to 6.2 bits. sigrok read 133 enumerations with 27,132 packets, none different. None of the 40 sessions of the control passed. All 133 with 1.5 times the jitter did.

Two faults were found and repaired before the rules were written, with the seeds for development. After a packet with a wrong CRC, the idle line gives one byte more, and the program then waited for an end that had passed. And while it skipped a packet, it could take two edges with D+ and D- apart for the end.
