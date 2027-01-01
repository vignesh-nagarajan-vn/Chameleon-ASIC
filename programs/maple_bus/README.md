# Maple bus (SEGA Dreamcast)

Public draw #6, group (a). All words are new.

| Role | Program |
| --- | --- |
| Sender, 2 Mbit/s | `maple_tx.cham`, one engine, loaded at address 0 |
| Receiver | `maple_rx.cham` on two engines, one per clock phase |

The two lines take turns as clock and data. `maple_tx` has one straight piece of
code for each pair of bits and jumps to it with `OUT pc`. The receiver gives each
engine one clock line, so each of them has 7 instructions per bit.

Each receiver writes its bits into a ring of 64 words and goes on at the start of the
ring, also in the middle of a frame. Until 2027-01-01 a frame that came to the end went
on behind the ring (FV-91). `chip_maple_ring_end` tests it.

The console and the peripheral use the same two programs. Only the words differ. The
host adds the check byte and joins the two bit streams.

Source: [Notes on the Maple bus by M. Comstedt](http://mc.pp.se/dc/maplewire.html),
start and end sequence. Opened and compared on 2026-12-25. The end sequence of the
program lacked one pulse of SDCKB. It is fixed. Sega's own document is not public.

Limits: the lines need pull-ups. The receiver needs data that stays 150 ns after the
clock edge, which 2 Mbit/s gives. No occupancy or reset patterns. A frame of the
receiver ends 3 us after its last edge. The start pattern may be slower: SDCKA can rest
for 10 us in it. A frame can have up to 126 words of data: with more, one frame is
longer than the ring.

**What the host has to do, and by when.** A word of the ring has the 32 bits of 32 us at
2 Mbit/s. So the first word of a frame is written over when 2.0 ms of bits have come
after it. The host has to read a frame before that. If it is late it gets words of a
later frame, and nothing tells it: the report is the same. The program does not look if
a word was read. Found by [formal/ontime](../../formal/ontime/README.md#what-it-found).
