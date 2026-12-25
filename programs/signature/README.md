# Signature analysis

Public draw #30, group (a), class `X-NOPROTO`: a 16-bit register over a data line, gated
by START and STOP, as in the service manuals of the 1980s.

| Role | Program | New words |
| --- | --- | --- |
| Signature analyser, up to 1 MHz | `sig_analyser.cham` | all |
| Pattern source of the circuit under test | `sig_stimulus.cham` | all |

The engine computes the register itself, one bit per clock, with feedback from bits 7, 9,
12 and 16. The host only turns 16 bits into the four letters 0 to 9, A, C, F, H, P and U.

Source: Hewlett-Packard Application Note 222, known from general use. Not opened in this
session.

Limits: the instruments of the time took 10 MHz and more. The clock edge is fixed to
falling, START and STOP to rising; the invert bits of the crossbar can turn the pins of
the source, not the inputs.

Decoder fault: with its default options the drawn decoder counts every sample as a clock
in pysigrok, because it hands the word "falling" to a wait() that knows only "f". The
test passes `clk_edge` as "f". Nothing else in the decoder changes.
