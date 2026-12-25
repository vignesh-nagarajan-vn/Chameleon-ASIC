# STM32F1 debug port over JTAG

Public draw #9, group (b): a message format on JTAG. No new program words:
`programs/jtag/jtag.cham` is the debugger.

The chain has two TAPs. A 4-bit instruction for the Cortex-M3 goes first, then five
ones to put the boundary scan TAP in BYPASS. Each 35-bit access carries one more bit
for it. The test reads IDCODE, powers up the debug port, writes two words to the SRAM
of a model and reads them back, at 2.5 MHz.

Sources: ARM IHI 0031 (ADIv5) for DPACC, APACC and the registers, and ST RM0008
section 31.6 for the chain. Both known from general use, not opened in this session.

Limits: debugger role only. The chip as the STM32 side was not built. ABORT and WAIT
answers are not tested.
