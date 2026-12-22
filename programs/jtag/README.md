# jtag

A JTAG controller with a two-instruction loop, added after the RTL freeze as part
of the blind protocol challenge. The engine shifts (TMS, TDI) pairs out and
TDO back in, one bit per TCK cycle; the host builds every TAP sequence.
This is the vector interface of Xilinx Virtual Cable, so a host can bridge
it to `openocd` or Vivado.

Pins: TCK on engine pin 0 (side-set), TMS on 1, TDI on 2, TDO on input 3.
Set `OUT_BASE` 1, `IN_BASE` 3, `AUTOPULL` 1, `AUTOPUSH` 1 and `PUSH_BITS` 16.
Each 32-bit host word carries 16 pairs, first pair in bits 1:0 (TMS in the
even bit). Each word returns one RX word with 16 TDO bits in bits 31:16,
first bit in bit 16.

`tools/chameleon/host.py` has `jtag_words`, which packs TMS and TDI lists.
The chip test `test/test_jtag_chip.py` resets a TAP model, reads its
32-bit IDCODE through Shift-DR, loads an instruction through Shift-IR and
checks the result with sigrok's `jtag` decoder.
