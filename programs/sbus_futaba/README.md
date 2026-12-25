# Futaba SBUS

Public draw #20, group (b): a message of 25 bytes on UART. The link needs 8E2 on an
inverted line, which the library's `uart_tx` and `uart_rx` (8N1) do not do.

| Role | Program | New words |
| --- | --- | --- |
| Receiver of the remote control (sends SBUS) | `sbus_tx.cham`, a UART sender for frames of any length | all |
| Flight controller | `sbus_rx.cham` | all |

The host packs 16 channels of 11 bits and the flags. The inverted line is the invert bit
of the pin's route.

Source: no public document by Futaba. The format is common knowledge from open flight
controllers.

Limits: the test runs at 200 kbaud, twice the real rate, to save simulation time.
