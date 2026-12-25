# ARM ITM and DWT trace

Public draw #50, group (b), on UART as on the SWO pin. No new program words.

| Role | Programs |
| --- | --- |
| Target (sends the trace) | `programs/uart_tx/uart_tx.cham` |
| Probe | `programs/uart_rx/uart_rx.cham` |

The host builds the packets: synchronization, software packets of 1, 2 and 4 bytes, event
counters, exception entry and exit, PC samples, data trace, time stamps and overflow.

Source: ARMv7-M Architecture Reference Manual, appendix on the debug packets, known from
general use. Not opened in this session.

Limits: 250 kbaud, because host software feeds every byte. sigrok has no name for the
synchronization packet and shows it as unhandled.
