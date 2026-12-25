# usb_break

Breakpoints in a USB low-speed cable. The chip sits between a computer and any
low-speed device: a keyboard, a mouse. When a report matches a breakpoint, the
chip keeps it. The host reads the report, may change it, and lets it go.
Neither side needs any change.

USB has no line to hold low. But a device with nothing to say answers NAK, and
the computer asks again, for as long as it takes. So the chip answers NAK until
the device's own answer is here, and a breakpoint is an answer that is held
back.

Three engines, both lanes, 561 words of the shared memory and about 60 more for its
state. `tools/chameleon/usbbreak.py` is the host side.

| Program | Engine | Does |
|---|---|---|
| `usb_break_up` | 0, on lane 0 | The device that the computer sees |
| `usb_break_reset` | 1 | Watches for a bus reset |
| `usb_break_down` | 2, on lane 1 | The host that the device sees |

Each lane sends and receives. `usbbreak.setup` gives every write from reset to
running. By default the computer is on `uio[1:0]` and the device on `uio[3:2]`,
D- first. The board needs the usual resistors: 1.5 kohm from the computer's D-
to 3.3 V, and 15 kohm from each of the device's lines to ground.

**The chip knows nothing about the device.** It has no descriptors. Every
request goes to the device and every answer comes from it: data, STALL, or
silence. It follows `SET_ADDRESS`, because it has to know its own address, and
it copies a bus reset. When it has nothing to send, it sends the keep-alive
signal every 1.25 ms, so the device does not fall asleep. While a report is
held, other requests still pass. If the device does not take a SETUP in three
tries, the chip gives up, and the computer hears silence when it asks for the
answer.

**Breakpoints.** Four slots, `slot0` to `slot3`, of four instructions each. The
host writes them while the bus runs.

| `usbbreak` call | Holds |
|---|---|
| `breakpoint(p, slot, index, value, mask)` | A report whose byte `index`, under `mask`, equals `value` |
| `every_report(p, slot)` | Every report: a single step on the cable |
| `empty(p, slot)` | Nothing |

A byte that a short report does not have counts as 0. In a keyboard's report,
byte 0 has the modifier keys and byte 2 the first key.

**At a stop** the engine raises its interrupt. The words from `BYTES` on have
the report, one byte a word, and the word before has its length. Write what you
want changed, then do the writes of `release()`. The chip computes the CRC when
it sends.

**Limits.**

- Low speed only (1.5 Mbit/s). Full speed is too fast for the engines.
- Breakpoints work on reports (interrupt IN). Control transfers pass and cannot
  be stopped.
- While a report is held at a breakpoint, a device's other report endpoints
  wait too. Two are supported. A low-speed device may not have more (USB 2.0,
  5.3.1.2).
- Each answer takes one more poll than on a direct cable, because the first poll
  only starts the transfer. A keyboard polled every 8 ms is 8 ms later.
- If a device misses the ACK to a report, it sends the report again, as USB
  wants. The chip stops on both. The computer drops the second one.
- If the computer resets the bus at a stop, the held report is lost. The
  interrupt stays until `release()`, which then does nothing. The word at `HELD`
  is 1 only while a report is held.
- No sleep and wake-up: the computer's suspend is not passed on.

Tests: [test_usb_break_chip.py](../../test/test_usb_break_chip.py) through the
chip pins, with sigrok on both cables. One test holds a key for longer than the
3 ms after which a device would sleep.
[faults.py](../../demos/usb-break/faults.py) runs random traffic with damaged
packets on a faster simulator. It found two of the faults that are fixed here:
the chip once asked for a report that nobody wanted, and it lost the data of a
request when the device's first ACK was damaged.

A second reader wrote
[test_cross_usb_break_chip.py](../../test/test_cross_usb_break_chip.py) before
opening the program: 19 tests now, with both clocks 1.5 % off, lost, damaged and
cut packets, and resets at any moment. It found FV-37 to FV-42 in
[firmware-verification.md](../../docs/firmware-verification.md), all fixed.

A third session ran the random traffic without damage and found FV-55 to FV-57:
a second report endpoint that was never served, one that blocked the first, and
keep-alives that were a bit too long. `faults.py` now has both kinds of run, and
one with spikes of 50 ns on the lines. `usbbreak.setup` sets the glitch filter
of the four pins to 8 clocks. Without it, dense spikes stop the cable.

The program also runs on the RTL and on the golden model together, every register
compared on every clock (`lockstep_usb_break` in
[test_lockstep.py](../../test/lockstep/test_lockstep.py)). That traffic found FV-58:
after a damaged report the chip could start to send too early.

A search through every state of the two report endpoints found FV-59: an endpoint
that is polled less often than the other could be left out for good
([formal/usb](../../formal/usb/README.md)). It now closes: no report is lost, and
each endpoint gets its turn, whatever the other one does.
