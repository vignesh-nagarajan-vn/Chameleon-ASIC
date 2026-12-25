# S/PDIF

Public draw #32, group (a): biphase mark code with preambles that break it, at the full
rate of 44.1 kHz (5.6448 million half cells per second).

| Role | Program | New words |
| --- | --- | --- |
| Sender | `programs/lfast/lfast_tx.cham` with another lane clock | the half cells in memory |
| Receiver | `spdif_rx.cham`, lane 1 | all |

A half cell is 177 ns, less than 3 engine ticks, so a lane keeps the clock. The host
makes the half cells (biphase mark and preambles) and turns them back into bits. The
receiver finds a block by its preamble B with the lane's sync matcher.

Source: IEC 60958-1, not open. Known from general use.

Limits: the sound is a block in memory, not a stream. A stereo frame needs 4 words of
half cells every 22.7 us, and the host SPI brings about one word in 12 us. So a stream
needs a loop in memory, or the encoder in an engine, which is not written.
