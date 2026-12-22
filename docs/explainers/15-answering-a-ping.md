# 15. Answering a Ping

**What it shows.** Linux sends a ping to the chip and the chip answers by
itself. The host loads two programs and is not needed again. No gate was added
for this: it was written after the hardware was frozen.

**What a ping is.** The sender first asks the whole network "who has address
192.168.0.2?". That is ARP. The owner answers with its hardware address. Then
the sender transmits a packet with some data, and the owner returns the same
data. Checksums protect the headers and the data.

**Who does what on the chip.**

- *Lane 1* turns the line into bits, finds the start of the frame and checks
  the 32-bit CRC at its end.
- *Engine 1* stores the frame in the program memory, four bytes at a time. When
  the CRC is right, it compares the address with ours and edits the frame into
  its answer.
- *Engine 0* sends the frame through lane 0, which adds a new CRC.
- *A flag* from engine 1 to engine 0 says "an answer is ready".

**The trick with the checksum.** An answer swaps the two addresses. A sum does
not care about order, so the IPv4 checksum stays right. One more byte changes
from 8 to 0, so the ICMP checksum must grow by the same amount. The chip never
adds up the data, however long the packet is.

**The bug worth knowing.** The first version answered every ping of a slow
sequence and half of a fast one. It waited for the whole answer to leave
before it listened again, and by then the next request had started. Now it
listens at once and writes the next request into the same buffer, behind the
sender. Both move at the same speed and the sender has a head start, so they
do not meet. If a frame arrives before the sender has started, it is dropped
and counted.

**Questions a judge may ask.**

- *Who checks it?* The Linux kernel and the `ping` program. The part that turns
  frames into line edges was written for the demo. It does not look into the
  frames, beyond their CRC.
- *Does Linux see a real network card?* It sees a virtual one, a TAP device,
  whose cable ends at the pins of the simulated chip.
- *Would it work on a real cable?* It needs a transformer and a few resistors,
  and more margin than it has: the receiver takes 8.3 ns of edge jitter and the
  standard asks for 13.5.
- *Can it do TCP?* Not in this program. The two programs use 213 of the 1,024
  words and the buffer takes 384 more, so there is room for something small,
  such as UDP.
