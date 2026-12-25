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
