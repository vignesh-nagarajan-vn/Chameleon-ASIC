# ping

The chip answers ARP and IPv4 ping on 10BASE-T, alone. The host loads two
programs, starts them and is not needed again. Written after the freeze, in
firmware only.

| Program | Engine | Lane | Words |
|---|---|---|---|
| [ping_answer.cham](ping_answer.cham) | 1 | 1 | 161 |
| [ping_send.cham](ping_send.cham) | 0 | 0 | 52 |

Linux pings it in [demos/ping](../../demos/ping/README.md).

## How it works

`ping_answer` receives a frame into program memory the way
[eth10_rx](../10base_t/README.md) does. The lane finds the start of the frame,
decodes Manchester and checks the FCS. The program then compares the header
fields with `ld` and `cmp`, and turns a request into its answer in place:

- **ARP:** the sender's addresses move to the target fields, ours go into the
  sender fields, and the operation becomes 2.
- **Ping:** the MAC and IP addresses swap sides and the ICMP type changes from
  8 to 0. The IPv4 checksum stays right, because a sum does not depend on the
  order. The ICMP checksum grows by 8 at the byte that changed, in ones'
  complement, so the data is never summed.

`ping_send` sends the buffer with a fresh preamble. The lane adds the FCS.
Without frames it sends a link pulse every 16 ms.

**One buffer, two frames.** The next request may arrive while an answer is
still leaving. It is written into the same buffer, behind the reader, and both
move at 10 Mbit/s. Event flag 0 says that an answer is waiting to be read. A
frame that starts while it is set would overwrite that answer, so it is
dropped and counted.

The reader stays about 3 us ahead. It has read word k at most 3.2 k us after it
clears the flag. The writer completes word k 3.2 (k + 1) us after its start,
and it starts after the flag is clear. Clocks 100 ppm apart each way cost
0.24 us over the longest frame.

## Setup

Lanes, pins and engine settings are those of `eth10_rx` and `eth10_tx`:
`host.eth10_rx_lane_regs()` for lane 1, `host.eth10_tx_lane_regs()` for lane
0, receive on lane 1 `rx_p` and engine input 0, transmit from lane 0 `line_p`
and `line_n`, DIV 1.0, OUT_RIGHT and IN_RIGHT 1.
[demos/ping/mkload.py](../../demos/ping/mkload.py) lists every SPI write.

The address is 192.168.0.2 with MAC 02:00:00:43:48:4d. A host can write others
to the words at `mac01`, `mac25` and `ip`. Counters: `answers`, `bad_fcs`,
`dropped`. The buffer is 0x280 to 0x3FF, with 0x27F as the mailbox between the
programs.

## Tests

[test_ping_chip.py](../../test/test_ping_chip.py) drives the pins with the
sender model of the 10BASE-T tests. scapy builds the requests and recomputes
the checksums of the answers.

- ARP, then pings of 0, 18 to 21 and 56 bytes: every length modulo 4.
- 1,472 bytes, a full 1518-byte frame, once with a checksum that wraps.
- 10 requests at the minimum gap of 9.6 us: 10 answers.
- Mixed lengths at the minimum gap: each answer is whole and each loss counted.
- The closest follower: a request that arrives 0.1 us too early for the buffer is
  dropped, and one that is just in time leaves both answers whole.
- Must stay silent: other addresses, fragments, IPv4 options, UDP, IPv6, an
  echo reply, an ARP reply, a wrong FCS.

## Limits

- No ICMP errors, no IP options, no fragments, no UDP or TCP.
- The IPv4 and ICMP checksums of a request are not checked. The FCS is. An
  error in a request is still an error in the answer, so the sender sees it.
- The IPv4 total length is not checked. The answer is as long as the frame.
- An echo request with an ICMP code other than 0 gets no answer. Neither does a
  frame shorter than 64 octets.
- Frames a little over the 1518-octet limit are answered (1519 and 1532 were).
  Frames of 1536 octets and more are not.
- When the ICMP sum of the answer is zero, its checksum is 0xFFFF and not 0
  (RFC 1624 section 3). A receiver that sums the packet accepts both.
- The answer keeps the request's TTL.
- Any destination MAC is accepted when the IP address is ours.
- Short requests right behind a long one can be lost, because one answer waits
  at a time.
- Full duplex is assumed: it does not listen for collisions.
- The limits of [10base_t](../10base_t/README.md) on edge jitter apply.
