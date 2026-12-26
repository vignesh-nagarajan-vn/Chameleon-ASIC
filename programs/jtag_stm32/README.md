# STM32F1 debug port over JTAG

Public draw #9, group (b): a message format on JTAG. No new program words:
`programs/jtag/jtag.cham` is the debugger.

The chain has two TAPs. A 4-bit instruction for the Cortex-M3 goes first, then five
ones to put the boundary scan TAP in BYPASS. Each 35-bit access carries one more bit
for it. The test reads IDCODE, powers up the debug port, writes two words to the SRAM
of a model and reads them back, at 2.5 MHz.

Source: [ARM IHI
0031G](https://documentation-service.arm.com/static/622222b2e6f58973271ebc21), B2.2, B3
and C2. Opened and compared on 2026-12-25. The registers agree with it, and the chain
agrees with [ST RM0008](https://www.st.com/resource/en/reference_manual/cd00171190.pdf),
section 31.5.

Limits: debugger role only. The chip as the STM32 side was not built. ABORT and WAIT
answers are not tested.
