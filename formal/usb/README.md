# Two Report Endpoints on the USB Breakpoint Program

**A fault is open.** `usb_break` can leave one report endpoint out for good. The [statement](statement.md) says that this must not happen. It holds only with one more assumption, and the golden model and the RTL confirm the fault.

| Command | Time | Shows |
|---|---|---|
| `python3 formal/usb/endpoints.py` | 70 s | The results below, for the program of today, the one before `a4a4e3a` and the repaired one |
| `python3 formal/usb/endpoints.py --long` | 25 min | The same with SETUP and OUT requests on endpoint 0. It ran on a machine with 15 GB of memory, with little left over |
| `python3 formal/usb/packets.py` | 20 s | The trace of the open fault on the golden model |
| `python3 -m pytest tools/tests/test_timing_usb.py` | 45 s | The search finds old and planted faults |

## The Fault

The computer asks for endpoint 2 twice as often as for endpoint 1, and first for 2 when it asks for both. The device always has a report on 2. Then the computer never gets a report of 1.

| Frame | The computer asks for | What happens |
|---|---|---|
| 1 | 2 | NAK. The chip starts to fetch from 2 |
| 1 | 1 | NAK. The chip is busy, so it writes the question down in word `30F` |
| 2 | 2 | The computer gets the report of 2. The chip forgets that it owes 1 a turn |
| 3 | 2, then 1 | As frame 1 |

- **Golden model:** in 8 frames, 4 reports of endpoint 2 and none of 1. The chip never asks the device for 1.
- **RTL** (the simulator of `demos/usb-break`), polls 8 ms and 16 ms apart, 100 frames: 50 reports of 2, none of 1. With both polled every 8 ms it is 50 and 49.
- **Where it hurts:** a keyboard and a mouse in one device, when the mouse is polled more often. While the mouse moves, keys may not arrive. The usual keyboard has one endpoint and is not affected.
- **Why:** the word `30F` is read when the device says NAK, and when a report is put aside. It is not read when the computer takes a report, or takes a STALL or a silence (`reported` and `once1`).

The program is unchanged. [candidate.patch](candidate.patch) reads the word in these two places too. With it the statement is proved with no assumption about the other endpoint. On the RTL endpoint 1 then gets 25 reports of 50 polls, as many as the chip can give, since each takes two polls. With the patch `faults.py` passes on four seeds, and so do all chip tests of this program, its lockstep and its Python tests. The Linux demo was not run with it.

## What Is Proved

For the program of today, with the two engines at every relative speed that the assumptions allow:

1. **No report is lost or mixed up.** Each report that the chip has acknowledged to the device reaches the computer, on its own endpoint, before any later one.
2. **An endpoint that the computer asks for again and again gets its reports, if** the computer never asks twice for the other endpoint before it asks for this one. Equal polling intervals do that. The other endpoint may also be forgotten for good.

| Requests on endpoint 0 | States | Program of today | With the repair |
|---|---|---|---|
| None | 0.3 million | 1 and 2 hold | Both hold, and 2 with no assumption about the other endpoint |
| IN | 2.3 million | The same | The same |
| IN and SETUP | 57 million | The same | The same |
| IN and OUT | 79 million | The same | The same |
| IN, SETUP and OUT | Not finished | More than 15 GB of memory | Not tried |

**Assumed**, besides the five points of the statement:

- Requests on endpoint 0 end at some time. If the computer repeats one for ever and the device always says NAK, it can keep the reports out. The search finds that run too.
- A packet arrives whole or not at all. A damaged one counts as one that did not arrive.
- Reports of one byte, addresses 0 on both sides, and always the same data in a SETUP and an OUT.
- An engine that does not wait for its lane makes at least 2 steps between two packets. A step takes at most 26 ticks, and two packets are at least 205 ticks apart. So the engines may be more than three times slower than they are.
- The down engine reads each word of a packet buffer before the up engine writes that word again. This is measured, not proved: at least 67 bits lie between the two in 60 random runs of the golden model, with SETUPs 2 bits apart and data that needs the most stuffing.
- The code in the breakpoint slots takes at most 16 ticks and then hits or not.

**Not covered:** the data toggle, bus resets, damaged packets such as in FV-58, and the bytes of long reports.

## How It Works

[cable.cpp](cable.cpp) runs the words of the two engines, one instruction at a time, between a computer, a device and a host that do anything. It keeps the graph of all states. A report is its endpoint and the number of reports before it, so a count that never ends has few states.

An endless run in which an endpoint starves is a circle in this graph. In it the computer asks for the endpoint and gets nothing new, although the device, the ACKs and the host do their part again and again. The search looks for such a circle in every part of the graph.

## The Search Can Fail

- **FV-55 and FV-57:** with the program at `e004d80` the search finds both. The golden model gives no report in 6 frames with either.
- **Planted:** five faults. One gives a report as the wrong endpoint, one needs no ACK, one forgets a report put aside, one leaves its bytes behind, and one never lets a report go.
- **The model is right:** in random runs of the golden model every instruction, flag and stored word is a step of the search. The runs have requests on endpoint 0, lost ACKs, STALL, silence and stops. One more run sends SETUPs as fast as USB allows.
- **What the comparison corrected:** SE0 that is over before the second look, a chip that hears itself, the packet behind a token, and two rules about the speed that were too strict.
- **Nothing important is left out:** the command lists every instruction that never runs. With `--long`, 473 of 527 run. The others serve damaged packets, bus resets and errors.
