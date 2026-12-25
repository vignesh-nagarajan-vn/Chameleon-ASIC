# Two Report Endpoints on the USB Breakpoint Program

`usb_break` passes the reports of a device with two report endpoints, such as a keyboard and a mouse in one. The [statement](statement.md) says that no report is lost and that neither endpoint is left out. It was written before the search. The search found a fault, FV-59. The program is repaired, and the statement now holds.

| Command | Time | Shows |
|---|---|---|
| `python3 formal/usb/endpoints.py` | 1 min | The results below, for the program of today and two old ones |
| `python3 formal/usb/endpoints.py --long` | 12 min | The same with SETUP and OUT requests on endpoint 0. About 9 GB of memory |
| `python3 formal/usb/usb_golden.py` | 20 s | FV-59 on the golden model, before and after the repair |
| `python3 -m pytest tools/tests/test_timing_usb.py` | 90 s | The search finds old and planted faults |

## What Is Proved

With the two engines at every relative speed that the assumptions allow:

1. **No report is lost or mixed up.** Each report that the chip has acknowledged to the device reaches the computer, on its own endpoint, before any later one.
2. **No endpoint is left out.** An endpoint that the computer asks for again and again gets its reports. Nothing is assumed about the other endpoint.

| Requests on endpoint 0 | States | Result |
|---|---|---|
| None | 0.3 million | Both hold |
| IN | 2.0 million | Both hold |
| IN and SETUP | 47 million | Both hold |
| IN and OUT | 64 million | Both hold |
| SETUP and OUT | 32 million | Both hold |
| IN, SETUP and OUT | Stopped at 101 million | No report lost up to there. That is no proof. The whole search needs more than 15 GB of memory |

The last row matters: a control transfer that moves data uses all three. So the proof covers transfers without data, and the pieces of the others in pairs, but not a whole transfer with data.

**Assumed**, besides the five points of the statement:

- Requests on endpoint 0 end at some time. If the computer repeats one for ever and the device always says NAK, it can keep the reports out. The search finds that run too.
- A packet arrives whole or not at all. A damaged one counts as one that did not arrive.
- Reports of one byte, addresses 0 on both sides, and always the same data in a SETUP and an OUT.
- An engine that does not wait for its lane makes at least 2 steps between two packets. A step takes at most 26 ticks, and two packets are at least 205 ticks apart. So the engines may be more than three times slower than they are.
- The down engine reads each word of a packet buffer before the up engine writes that word again. This is measured, not proved: at least 67 bits lie between the two in 60 random runs of the golden model, with SETUPs 2 bits apart and data that needs the most stuffing.
- The code in the breakpoint slots takes at most 16 ticks and then hits or not.

**Not covered:** the data toggle, bus resets, damaged packets such as in FV-58, the bytes of long reports, the CRC and the levels on the lines. The search also does not ask that the chip answers with NAK or STALL. If it said nothing instead, both results would still hold. The chip tests cover these.

## How It Works

[cable.cpp](cable.cpp) runs the words of the two engines, one instruction at a time, between a computer, a device and a host that do anything. It keeps the graph of all states. A report is its endpoint and the number of reports before it, so a count that never ends has few states.

An endless run in which an endpoint starves is a circle in this graph. In it the computer asks for the endpoint and gets nothing new, although the device, the ACKs and the host do their part again and again. The search looks for such a circle in every part of the graph.

## The Fault: FV-59

The computer asks for endpoint 2 twice as often as for endpoint 1, and first for 2 when it asks for both. The device always has a report on 2. Then the computer never got a report of 1.

| Frame | The computer asks for | What happened |
|---|---|---|
| 1 | 2 | NAK. The chip starts to fetch from 2 |
| 1 | 1 | NAK. The chip is busy, so it writes the question down in word `30F` |
| 2 | 2 | The computer gets the report of 2. The chip forgot that it owed 1 a turn |
| 3 | 2, then 1 | As frame 1 |

- **On the golden model:** in 12 frames, 6 reports of endpoint 2 and none of 1. After the repair 6 and 3. Endpoint 1 was asked for 6 times, and each report takes two questions.
- **Where it hurt:** a mouse beside a keyboard in one device, if the mouse is polled more often. While the mouse moved, keys did not arrive. A keyboard with one endpoint was not affected.
- **Why:** the word `30F` was read when the device said NAK and when a report was put aside, but not when the computer took a report, a STALL or a silence. Now it is (`gone` in the program).

## The Search Can Fail

- **FV-55 and FV-57:** with the program at `e004d80` the search finds both. The golden model gives no report in 6 frames with either.
- **FV-59:** the search finds it in the program before the repair, see above.
- **Planted:** five faults. One gives a report as the wrong endpoint, one needs no ACK, one forgets a report put aside, one leaves its bytes behind, and one never lets a report go.
- **Random:** 161 random one-bit changes. The search rejects 45 and does not know the instruction in 32. Of the 84 that pass, 16 do harm outside the two results, and the chip tests catch them ([details](../../docs/firmware-verification.md#a-fault-that-a-search-found)).
- **The model is right:** in random runs of the golden model every instruction, flag and stored word is a step of the search. The runs have requests on endpoint 0, lost ACKs, STALL, silence and stops. One more run sends SETUPs as fast as USB allows.
- **What the comparison corrected:** SE0 that is over before the second look, a chip that hears itself, the packet behind a token, and two rules about the speed that were too strict.
- **Nothing important is left out:** the command lists every instruction that never runs. With `--long`, 477 of 531 run. The others serve damaged packets, bus resets and errors.
