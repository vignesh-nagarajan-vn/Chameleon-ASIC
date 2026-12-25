# ARM ITM and DWT trace

Public draw #50, group (b), on UART as on the SWO pin. No new program words.

| Role | Programs |
| --- | --- |
| Target (sends the trace) | `programs/uart_tx/uart_tx.cham` |
| Probe | `programs/uart_rx/uart_rx.cham` |

The host builds the packets: synchronization, software packets of 1, 2 and 4 bytes, event
counters, exception entry and exit, PC samples, data trace, time stamps and overflow.

Source: [ARMv7-M Architecture Reference Manual, DDI
0403E.e](https://documentation-service.arm.com/static/606dc36485368c4c2b1bf62f), D4.2
and D4.3. Opened and compared on 2026-12-25. The program and the test agree with it.

Limits: 250 kbaud, because host software feeds every byte. sigrok has no name for the
synchronization packet and shows it as unhandled.
