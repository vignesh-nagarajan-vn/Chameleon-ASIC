# Maple bus (SEGA Dreamcast)

Public draw #6, group (a). All words are new.

| Role | Program |
| --- | --- |
| Sender, 2 Mbit/s | `maple_tx.cham`, one engine, loaded at address 0 |
| Receiver | `maple_rx.cham` on two engines, one per clock phase |

The two lines take turns as clock and data. `maple_tx` has one straight piece of
code for each pair of bits and jumps to it with `OUT pc`. The receiver gives each
engine one clock line, so each of them has 7 instructions per bit.

The console and the peripheral use the same two programs. Only the words differ. The
host adds the check byte and joins the two bit streams.

Source: [Notes on the Maple bus by M. Comstedt](http://mc.pp.se/dc/maplewire.html),
start and end sequence. Opened and compared on 2026-12-25. The end sequence of the
program lacked one pulse of SDCKB. It is fixed. Sega's own document is not public.

Limits: the lines need pull-ups. The receiver needs data that stays 150 ns after the
clock edge, which 2 Mbit/s gives. No occupancy or reset patterns. A frame of the
receiver ends 3 us after its last edge. The start pattern may be slower: SDCKA can rest
for 10 us in it.
