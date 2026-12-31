# USB Full Speed: Can the Frozen Chip Receive It?

An experiment, not a supported protocol. The chip speaks USB low speed (1.5 Mbit/s). [PLAN.md](../../docs/PLAN.md) calls receiving at full speed (12 Mbit/s) "marginal", because a bit is only 5 clocks. This folder tries it in simulation, with programs only. `git diff rtl-freeze-2 -- hw src` stays empty. Nothing here counts in the numbers of the project.

## Rules of the run that counts

Written and pushed before the run. Seeds from 1000 on, which nobody used before. Each packet is a random token, data packet with 0 to 64 bytes, or handshake, at a random time against the chip's clock.

**The line.** Every edge moves by 4.5 ns, to one side or the other at random. Edges from J to K also come 4.75 ns late and those back 4.75 ns early. So the time between two neighboring edges is wrong by up to 18.5 ns, and between two edges of the same kind by up to 9 ns. These are the limits that a full-speed receiver has to accept, as chip data sheets give them ([NXP LPC1769 and its family](https://datasheetq.com/pdf-html/449602/Philips/51page/LPC1767.html?lang=en), which also gives the 82 ns below). D- changes up to 14 ns before or after D+. The USB specification itself could not be opened from this session.

- **R1.** 21,000 good packets at this limit, a third of them each from a sender that is 0.25% slow, right, and 0.25% fast. And 4,000 packets whose SE0 at the end lasts only 82 ns. It passes if every byte is right, every data packet is called good, and nothing else comes out: 0 failures.
- **R2.** 4,000 data packets with one wrong bit, each followed by a good packet. It passes if no wrong packet is called good and no good one is lost.
- **R3.** The control. The same with `LDIV` 5.0, the plain setting. It has to fail, or the test does not see anything.
- **R4 and R5.** Reported without a limit: more jitter, and how close two packets may follow each other.
