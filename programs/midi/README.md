# MIDI

Public draw #68, group (b), on UART. No new program words.

| Role | Program |
| --- | --- |
| Out | `programs/uart_tx/uart_tx.cham` |
| In | `programs/uart_rx/uart_rx.cham` |

One test sends a message at 31250 baud. The other one sends and receives notes with
running status, a clock inside a message, a pitch bend, a pressure and a system exclusive
message at 250 kbaud.

Source: [MIDI 1.0 detailed
specification](https://midi.org/wp-content/uploads/wpforo/default_attachments/1756766571-MIDI-Specs.pdf),
hardware, data format, channel and system messages. Opened and compared on 2026-12-25.
The program and the test agree with it.

Limits: the current loop and the optocoupler are outside the chip. Host software makes
and reads the messages.
