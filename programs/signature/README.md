# Signature analysis

Public draw #30, group (a), class `X-NOPROTO`: a 16-bit register over a data line, gated
by START and STOP, as in the service manuals of the 1980s.

| Role | Program | New words |
| --- | --- | --- |
| Signature analyser, up to 1 MHz | `sig_analyser.cham` | all |
| Pattern source of the circuit under test | `sig_stimulus.cham` | all |

The engine computes the register itself, one bit per clock, with feedback from bits 7, 9,
12 and 16. The host only turns 16 bits into the four letters 0 to 9, A, C, F, H, P and U.

START and STOP can be one wire: the gate then lasts from one rise to the next. If DATA, START
or STOP change right after the falling edge of CLOCK, give these three inputs a glitch filter
of 8 clocks. It delays them by 133 ns against CLOCK, so the program still sees the old level.

The analyser gets the letters of HP's service manual from four
[recordings](../../docs/recordings.md) of an HP instrument. Before 2026-12-27 it did not. In
them START and STOP are one wire, and the program closed the gate after one clock (FV-79 in
[firmware-verification.md](../../docs/firmware-verification.md)).

Source: [HP Application Note 222-2](https://www.hpmemoryproject.org/an/pdf/an_222.pdf),
pages 4, 5, 7 and 15. Opened and compared on 2026-12-25. The register and the gate agree
with it. The example on page 4 (signature H953) is now part of the test.

Limits: the instruments of the time took 10 MHz and more. The clock edge is fixed to
falling, START and STOP to rising; the invert bits of the crossbar can turn the pins of
the source, not the inputs.

Decoder fault: with its default options the drawn decoder counts every sample as a clock
in pysigrok, because it hands the word "falling" to a wait() that knows only "f". The
test passes `clk_edge` as "f". Nothing else in the decoder changes.
