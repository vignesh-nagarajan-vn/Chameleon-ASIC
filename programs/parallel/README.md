# Parallel synchronous bus

Public draw #8, group (a). All words are new.

| Role | Programs |
| --- | --- |
| Sender, 8 data lines and clock | `parallel_tx.cham`, `parallel_clock.cham` |
| Receiver, 4 data lines per engine | `parallel_rx.cham`, twice for 8 lines |

There is no standard. The test checks setup and hold times against the clock edge.
With `DIV` 1.0 the sender makes 1.875 million items per second, in bursts of 8 items.
The host SPI is slower than that: it is the limit for long streams.

Limits: at most 13 input lines in total, so no 16-bit receiver. The receiver needs data
that stays about 150 ns after the clock edge. The RST line of the decoder is not used.
