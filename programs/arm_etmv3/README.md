# ARM ETM v3 instruction trace

Public draw #44, group (b), on UART as on the SWO pin. No new program words.

| Role | Programs |
| --- | --- |
| Target (sends the trace) | `programs/uart_tx/uart_tx.cham` |
| Probe | `programs/uart_rx/uart_rx.cham` |

The host builds the packets: A-sync, I-sync, both P-header formats, branches of 1 to 3
bytes in the alternative encoding, with and without an exception, and exception exit. The
test follows the program counter through all of them.

Source: ARM Embedded Trace Macrocell architecture specification (IHI 0014), known from
general use. Not opened in this session.

Limits: 250 kbaud, because host software feeds every byte. No data trace, no cycle counts
and only Thumb state.
