# ARM ETM v3 instruction trace

Public draw #44, group (b), on UART as on the SWO pin. No new program words.

| Role | Programs |
| --- | --- |
| Target (sends the trace) | `programs/uart_tx/uart_tx.cham` |
| Probe | `programs/uart_rx/uart_rx.cham` |

The host builds the packets: A-sync, I-sync, both P-header formats, branches of 1 to 3
bytes in the alternative encoding, with and without an exception, and exception exit. The
test follows the program counter through all of them.

Source: [ARM IHI
0014Q](https://documentation-service.arm.com/static/5f90158b4966cd7c95fd5b5e), 7.3,
7.10, tables 7-2, 7-9 and 7-11. Opened and compared on 2026-12-25. The program and the
test agree with it.

Limits: 250 kbaud, because host software feeds every byte. No data trace, no cycle counts
and only Thumb state.
