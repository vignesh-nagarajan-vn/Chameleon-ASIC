# Three questions about the layout

The chip tests exercise examples. A netlist comparison asks whether
synthesis and routing changed the logic. A delayed simulation asks
whether those examples still work when signals take time to travel.

## Did the logic change?

Imagine stopping both versions of the chip just before a clock edge.
Give them matching register values, pin inputs and memory read data.
Compare the outputs, memory requests and next register values.
An equivalence tool splits that comparison into smaller proofs.
A proof about one group of signals says nothing about an unmatched
register. Check the [partition results](../netlist-checks.md) before
claiming that the whole chip matches.

The SRAM is a black box. The comparison can check what the chip asks
the memory to do. It cannot tell us whether the memory stores a bit
correctly. The chip tests use the foundry's memory model for that.

## Did the signals arrive in time?

The layout tool writes propagation delays in a Standard Delay Format
file. A simulator uses them to delay the effects of input changes.
For example, the host must see the correct MISO bit when it samples
the SPI bus. A late bit can turn a valid register read into a wrong ID.
A pass only covers the waveforms we tried. Static timing analysis still
has to check paths that those tests never exercised.

## What did we exercise?

Line coverage counts instrumented lines of generated Verilog that ran.
Toggle coverage counts changes to individual bits. Going high and going
low count separately. Reset can contribute to both. A high score alone
does not say whether a test noticed a wrong answer. Mutation testing
asks that question by deliberately changing the design and checking
whether a test fails.
