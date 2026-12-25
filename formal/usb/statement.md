# What the USB Breakpoint Program Must Do

Written before the model and the search in this folder, from
[programs/usb_break/README.md](../../programs/usb_break/README.md) and USB 2.0. This time the
writer had read the program first, because the two faults to look for (FV-55 and FV-57) are
described in terms of the program.

The device has two report endpoints, 1 and 2. E is one of them, and the other one may do
anything.

## The Main Statement: No Endpoint Is Left Out

If the computer keeps asking for E, the chip keeps giving it reports of E.

Exactly: in every endless run in which all of these hold, the computer gets a new report of E
again and again.

1. The computer asks for E again and again, and the chip hears it.
2. If the chip asks the device for E again and again, the device answers with a report again
   and again. Between two reports it may say NAK or STALL, or be silent, as often as it likes.
3. If the chip offers a report of E again and again, the computer's ACK arrives again and
   again. The same for the chip's ACK to the device.
4. The host lets every held report go at some time.
5. The computer does not reset the bus.

Nothing is assumed about the other endpoint. The computer may ask for it always, never, or stop
at the worst moment. The device may have reports for it always, never, or stall it. Any ACK for
it may be lost.

## The Second Statement: No Report Is Lost or Mixed Up

A report that the chip has acknowledged to the device reaches the computer as the answer for
its own endpoint, before any later report of that endpoint, unchanged but for the edits of the
host. The computer may see a report twice only if it can tell by the data toggle.

## How Such a Proof Can Fail

The program before the two fixes is at commit `e004d80`. The main statement must be false for
it, in the way of FV-55 and in the way of FV-57.
