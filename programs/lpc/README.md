# LPC bus

Public draw #75, group (a): Intel's Low Pin Count bus, four data lines, a frame line and
a clock. New program words: 5, `lpc_host.cham`. The host software lays out the fields.

**Result: failed, because of two bugs in the drawn decoder.**

1. START is valid on the last clock with LFRAME# low, and the cycle type follows on the
   next clock (LPC 1.1, sections 4.2.1.1 and 4.2.1.12, figure 2). The decoder reads START one clock
   later. So it takes the type for START and the first address digit for the type.
2. In a memory write the data comes before the turn-around and SYNC
   (table 7). The decoder looks for it after SYNC.

The chip does a memory write and two memory reads against a model of the peripheral that
follows the document. All bytes are right on both sides. The test
`chip_lpc_decoder_fault` adds one clock after START, which the document does not allow.
Then the decoder prints the right types and addresses and the right bytes of the reads.

Source: Intel LPC Interface Specification 1.1 (251289-001), opened from the Internet
Archive.

Limits: host role only, memory cycles only. The clock is 0.94 MHz and stops between words.
The bus runs at 33 MHz, which the chip cannot do. No serial interrupts, DMA or firmware
cycles.

**What the host has to do, and by when.** The next word has to be in the FIFO 2.1 us
after the program took the last one, or 4.3 us with two words written ahead. If it is
late, LCLK stops high until it comes, and LAD and LFRAME# keep their levels. The comment
in `lpc_host.cham` says that it stops low. That is wrong. The model of the peripheral in
the test accepts the stop. If a real one does, I do not know. So write the words of a
cycle without a pause. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
