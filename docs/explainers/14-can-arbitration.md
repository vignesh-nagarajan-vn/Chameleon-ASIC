# 14. CAN on a Shared Bus

**What it shows.** Chameleon can be a full node on a CAN bus: it receives,
acknowledges, sends, and gives way to a more urgent message. No gate on the
chip was added for this. It is two programs, `can_rx` (88 words) and
`can_node_tx` (67 words), written after the hardware was frozen.

**How a CAN bus decides who talks.** All nodes share one wire, and any node
can pull it low. Low is 0. Two nodes may start in the same bit. Each sends its
message number, highest bit first, and reads the wire back. A node that sends
a 1 and reads a 0 knows that a lower number is on the wire. It stops at once.
The lower number goes on without a scratch, and the loser tries again later.

**Who does what on the chip.**

- *The lanes* do the bit work: the CRC, the extra bits after five equal ones,
  and finding the middle of each received bit. Their settings are numbers in
  registers.
- *Engine 1* sends. It gives the frame to its lane, and in each of the bits it
  compares what it sends with what is on the wire.
- *Engine 0* receives everything on the bus, the winner's frame included. It
  pulls the wire low in one bit near the end of a good frame. That is the
  acknowledge.
- *A flag* between the engines says "this frame is ours", so the chip does
  not acknowledge itself.

**Why not let the lane check the bits?** A lane compares nothing with the
wire. That check is specific to CAN, so it belongs in a program. An engine has
15 instruction slots per bit at 1 Mbit/s, and the check takes 2 of them.

**The bug worth knowing.** The first version passed at equal clock rates and
failed when the other node ran 0.2% faster. The sender joins a frame that
another node has just started, and it started its own first bit a little
late. The later bits were late too, and small clock differences used up
the rest. Now it skips its own first bit and starts with the second one, on
time. It works with clocks 0.6% apart. Crystals differ by about 0.01%.

**Questions a judge may ask.**

- *Who checks it?* sigrok's CAN decoder, and a CAN controller model written
  from the ISO text that arbitrates against the chip. The model and the
  firmware come from the same session, so the model alone would be weak
  evidence. sigrok is the outside judge.
- *Is it a complete controller?* No. It sends no error flags and keeps no
  error counters. After an error it stays silent, which the standard allows
  only for a node in the error-passive state.
- *Would it work on a car's bus?* It needs a CAN transceiver chip, and the
  transceiver must stay off until the program runs, because the chip's
  outputs are 0 after reset and 0 blocks the bus.
