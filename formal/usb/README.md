# Two Report Endpoints on the USB Breakpoint Program

**A fault is open.** `usb_break` can leave one report endpoint out for good. The [statement](statement.md) says that this must not happen. It holds only with one more assumption, and the golden model and the RTL confirm the fault.

| Command | Time | Shows |
|---|---|---|
| `python3 formal/usb/endpoints.py` | 70 s | The results below, for the program of today, the one before `a4a4e3a` and the repaired one |
| `python3 formal/usb/endpoints.py --long` | 4 min | The same, compared with 60 random runs of the golden model |
| `python3 formal/usb/golden.py` | 20 s | The trace of the open fault on the golden model |
| `python3 -m pytest tools/tests/test_timing_usb.py` | 90 s | The search finds old and planted faults |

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

The program is unchanged. [candidate.patch](candidate.patch) reads the word in these two places too. With it the statement is proved with no assumption about the other endpoint. On the RTL endpoint 1 then gets 25 reports of 50 polls, as many as the chip can give, since each takes two polls. `faults.py` passes with the patch on four seeds. The chip tests and the lockstep were not run with it.

## What Is Proved

For the program of today, with every relative speed of the two engines:

1. **No report is lost or mixed up.** Each report that the chip has acknowledged to the device reaches the computer, on its own endpoint, before any later one.
2. **An endpoint that the computer asks for again and again gets its reports, if** the computer never asks twice for the other endpoint before it asks for this one. Equal polling intervals do that. The other endpoint may also be forgotten for good.

**Assumed**, besides the five points of the statement:

- No request on endpoint 0 is under way, and the bus is not reset. With such requests the search did not finish: 93 million states without a lost report, which is no proof.
- A packet arrives whole or not at all. A damaged one counts as one that did not arrive.
- Reports of one byte, and addresses 0 on both sides.
- An engine that does not wait for its lane makes at least 6 steps between two packets. The command checks that: a step takes at most 22 ticks, and the shortest time between two packets is 205.
- The code in the breakpoint slots takes at most 16 ticks and then hits or not.

## How It Works

[cable.cpp](cable.cpp) runs the words of the two engines, one instruction at a time, between a computer, a device and a host that do anything. It keeps the graph of all states: 5.6 million. A report is its endpoint and the number of reports before it, so a count that never ends has few states.

An endless run in which an endpoint starves is a circle in this graph. In it the computer asks for the endpoint and gets nothing new, although the device, the ACKs and the host do their part again and again. The search looks for such a circle in every part of the graph. There is one, or there is none.

## The Search Can Fail

- **FV-55 and FV-57:** with the program at `e004d80` the search finds both, and the golden model repeats both traces.
- **Planted:** four faults. One gives a report as the wrong endpoint, one needs no ACK, one leaves the bytes behind, and one never lets a report go.
- **The model is right:** in random runs of the golden model every instruction, flag and stored word is a step of the search. This includes requests on endpoint 0 and lost ACKs. The comparison corrected the search five times: SE0 that is over before the second look, the chip that hears itself, two rules about the speed, and the packet behind a token.
- **Nothing important is left out:** 297 of the 527 instructions run. The command lists the others. They serve endpoint 0, damaged packets and the bus reset.
