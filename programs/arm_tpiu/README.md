# ARM TPIU, trace port formatter

Public draw #34, group (b): frames of 16 bytes on UART, as on the SWO pin. No new program
words.

| Role | Programs |
| --- | --- |
| Target (sends the trace) | `programs/uart_tx/uart_tx.cham` |
| Probe | `programs/uart_rx/uart_rx.cham` |

The host builds the frames: trace stream ids, bytes with their lowest bit moved to the
end of the frame, and the sync packet FF FF FF 7F. The test has three streams with
changes at every kind of place.

Source: [ARM IHI
0029E](https://documentation-service.arm.com/static/5f900a19f86e16515cdc041e), D4.2.
Opened and compared on 2026-12-25. The example frame of D4.2.1 is now part of the test.

Limits: 250 kbaud, because a host software feeds every byte. Real SWO runs at 2 Mbaud
and more. The parallel trace port is not part of this.
