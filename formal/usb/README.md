# Two Report Endpoints on the USB Breakpoint Program

`usb_break` passes the reports of a device with two report endpoints, such as a keyboard and a mouse in one. The [statement](statement.md) says that no report is lost and that neither endpoint is left out. It was written before the search. The search found a fault, FV-59. The program is repaired, and the statement now holds.

| Command | Time | Shows |
|---|---|---|
| `python3 formal/usb/endpoints.py` | 100 s | The results below, for the program of today and two old ones |
| `python3 formal/usb/endpoints.py --long` | 4 min | The same, compared with 60 random runs of the golden model |
| `python3 formal/usb/usb_golden.py` | 20 s | FV-59 on the golden model, before and after the repair |
| `python3 -m pytest tools/tests/test_timing_usb.py` | 90 s | The search finds old and planted faults |

## What Is Proved

With every relative speed of the two engines:

1. **No report is lost or mixed up.** Each report that the chip has acknowledged to the device reaches the computer, on its own endpoint, before any later one.
2. **No endpoint is left out.** An endpoint that the computer asks for again and again gets its reports. Nothing is assumed about the other endpoint.

**Assumed**, besides the five points of the statement:

- No request on endpoint 0 is under way, and the bus is not reset. With such requests the search did not finish: 93 million states without a lost report, which is no proof.
- A packet arrives whole or not at all. A damaged one counts as one that did not arrive.
- Reports of one byte, and addresses 0 on both sides.
- An engine that does not wait for its lane makes at least 6 steps between two packets. The command checks that: a step takes at most 22 ticks, and the shortest time between two packets is 205.
- The code in the breakpoint slots takes at most 16 ticks and then hits or not.

## How It Works

[cable.cpp](cable.cpp) runs the words of the two engines, one instruction at a time, between a computer, a device and a host that do anything. It keeps the graph of all states: 5.6 million. A report is its endpoint and the number of reports before it, so a count that never ends has few states.

An endless run in which an endpoint starves is a circle in this graph. In it the computer asks for the endpoint and gets nothing new, although the device, the ACKs and the host do their part again and again. The search looks for such a circle in every part of the graph. There is one, or there is none.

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

- **FV-55 and FV-57:** with the program at `e004d80` the search finds both, and the golden model repeats both traces.
- **FV-59:** the search finds it in the program before the repair, see above.
- **Planted:** four faults. One gives a report as the wrong endpoint, one needs no ACK, one leaves the bytes behind, and one never lets a report go.
- **The model is right:** in random runs of the golden model every instruction, flag and stored word is a step of the search. This includes requests on endpoint 0 and lost ACKs. The comparison corrected the search five times: SE0 that is over before the second look, the chip that hears itself, two rules about the speed, and the packet behind a token.
- **Nothing important is left out:** 302 of the 531 instructions run. The command lists the others. They serve endpoint 0, damaged packets and the bus reset.
