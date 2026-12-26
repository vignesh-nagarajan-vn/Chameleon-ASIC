# S/PDIF

Public draw #32, group (a): biphase mark code with preambles that break it, at the full
rate of 44.1 kHz (5.6448 million half cells per second).

| Role | Program | New words |
| --- | --- | --- |
| Sender | `programs/lfast/lfast_tx.cham` with another lane clock | the half cells in memory |
| Receiver | `spdif_rx.cham`, lane 1 | all |

A half cell is 177 ns, less than 3 engine ticks, so a lane keeps the clock. The host
makes the half cells (biphase mark and preambles) and turns them back into bits. The
receiver finds a block by its preamble B with the lane's sync matcher. If none comes within a block
(4.4 ms), the two wires are swapped. The host sets the inverted pattern, 0x17, and inverts
the half cells.

Source: [EBU Tech 3250](https://tech.ebu.ch/docs/tech/tech3250.pdf), 2.2 to 2.4. Opened
and compared on 2026-12-25. Could not be opened: IEC 60958-1 (not free). Preambles,
coding and parity agree with it. Its limit for jitter of a sender is 0.025 UI. Our edges
are up to 20 ns off, more than that. A receiver has to accept 0.25 UI.

Limits: the sound is a block in memory, not a stream. A stereo frame needs 4 words of
half cells every 22.7 us, and the host SPI brings about one word in 12 us. So a stream
needs a loop in memory, or the encoder in an engine, which is not written.
