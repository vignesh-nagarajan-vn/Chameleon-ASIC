Behavioural models of the IHP SRAM macro that holds the program memory, copied
unmodified from the PDK in use (`ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/verilog`,
PDK `e73adb40`). Apache-2.0, (c) IHP PDK Authors. Used for RTL and gate level
simulation only, with `-DFUNCTIONAL -DSIM` (test/Makefile). The layout comes
from the PDK through `MACROS` in `src/config.json`.

The core model is byte-identical to the one in TinyTapeout/ttihp-cmos5l-sram-example.
