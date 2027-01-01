# USB requests

Public draw #35, group (b): control and interrupt transfers on USB low speed, with the
chip as the host.

| Role | Program | New words |
| --- | --- | --- |
| Host, sends tokens and data | `programs/usb_ls/usb_ls_packets.cham` | none |
| Host, receives | `usb_host_rx.cham` | `usb_ls_rx` with two additions |
| Host, answers with ACK | `usb_ack.cham` | all |

A device waits at most 16 bit times (10.7 us) for the ACK, and the host software needs
longer. So the receiver sets a flag after a data packet with a right CRC16, and a third
engine sends the ACK. The test measures 2 to 7.5 bit times (USB 2.0, 7.1.18).

The test sends SET_CONFIGURATION (no data), SET_REPORT with one byte and an interrupt IN
of 8 bytes. sigrok names the last one a bulk transfer.

Source: [USB 2.0 specification](https://www.pjrc.com/teensy/beta/usb20.pdf), 7.1.18.1,
8.3.1 and 9.4. Opened and compared on 2026-12-25. The program and the test agree with
it.

Limits: `usb_ls_packets` cannot send a data packet with no bytes, so a control read such
as GET_DESCRIPTOR cannot end with its status stage. No keep-alive and no bus reset. The
host software must not send a new token before the ACK is out.

**What the host has to do, and by when.** The ACK waits for the host. A data packet of 6
to 8 bytes gives four words, the FIFO holds two, and the flag for the ACK comes after
the third. So the FIFO has to be empty when the packet begins, and the host has to read
the first word before the packet ends. That is 37 us (56 bit times) after the word came
for 8 bytes, and 27 us for 6. If it is late, the ACK is late by as much. After 16 bit
times the device takes it for lost and sends the data again, and nothing tells the host.
In one run on the model it came after 57 bit times. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
