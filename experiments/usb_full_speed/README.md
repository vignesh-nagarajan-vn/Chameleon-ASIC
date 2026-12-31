# USB Full Speed: Can the Frozen Chip Receive It?

An experiment, not a supported protocol. The chip speaks USB low speed (1.5 Mbit/s). [PLAN.md](../../docs/PLAN.md) calls receiving at full speed (12 Mbit/s) "marginal", because a bit is only 5 clocks. This folder tries it in simulation, with programs only. `git diff rtl-freeze-2 -- hw src` stays empty. Nothing here counts in the numbers of the project.

## Rules of the run that counts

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
