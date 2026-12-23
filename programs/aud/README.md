# aud

Renesas Advanced User Debugger (AUD) in branch trace mode: the target that
sends branch addresses, and the receiver on the debugger side. Sealed list
#36; decoder `aud`. Written from the SH7058 hardware manual, Rev. 3.0,
sections 20.3 and 27.3.12.

## Target: aud_target.cham

Pins and configuration: AUDCK on engine pin 0, AUDSYNC on pin 1, AUDATA0 to
AUDATA3 on pins 2 to 5, AUDRST on engine input 0. On engine 0 the pins are
`uo_out[5:0]` and `ui_in[0]` without routing. `OUT_RIGHT` 1, `OUT_BASE` 2,
`SIDE_BASE` 0, `IN_BASE` 0. A clock cycle is 4 ticks: `DIV` 0x100 gives
3.75 MHz, 0x180 gives 2.5 MHz.

TX word: a 32-bit branch destination address. The engine compares it with the
last address it sent in full and sends the command 1000, 1001, 1010 or 1011
and then 1, 2, 4 or 8 nibbles, low nibble first. AUDATA is 0011 in between.
AUDCK never stops. A new word cuts off an address that is still going out, as
a new branch does in the chip. A low AUDRST stops the output within two cycles,
also in the middle of an address, and sets the compared address to 0. Keep it
low for 10 cycles or more, as the manual asks.

Example: after `0x12345678`, the word `0x1234ABCD` goes out as A, then D, C,
B, A.

## Receiver: aud_receive.cham

Pins and configuration: AUDATA0 to AUDATA3 on engine inputs 0 to 3, AUDSYNC
on input 4, AUDCK on input 5. Inputs 6 and 7 must read 0 (input select 15).
`OUT_RIGHT` 1, `IN_RIGHT` 1, `IN_BASE` 0, `DIV` 0x100.

RX word: the full 32-bit address. The engine keeps the last full address and
puts the received nibbles into it. An address that is cut off is dropped.
Start the engine and reset the target together, so both compare with 0.

## Tested

In [test_aud_chip.py](../../test/test_aud_chip.py):

- The target at 3.75 MHz: addresses of all four sizes, each cycle checked
  against the manual, and AUDRST.
- Two words at once, at 469 kHz: the second cuts off the first, and the next
  address is compared with the last full one.
- The receiver at 2 MHz against a target model with a duty cycle of 40 to
  60 % and data that settles 0 or 33 ns after the clock, with cut-off
  addresses that have no idle cycle after them.
- Both engines wired together at 2.5 MHz.
- AUDCK period and duty cycle in every cycle, also while the engine compares
  addresses.
- sigrok reads the same addresses.
- Negative control: a flipped AUDATA bit and an AUDSYNC that ends early, for
  sigrok and for the receiver.

Tested a second time by a session that had not read the programs, in
[test_cross_aud_chip.py](../../test/test_cross_aud_chip.py), from the same manual:
every nibble as the first that differs, a second branch at every distance, AUDRST
at every place of an address (FV-22, fixed: the address went on to its end).

ISA features used: `LD` as a jump table, `LD` and `ST` for the last address,
and side-set for a clock that never stops.

## Limits

- The SH7058 runs AUDCK at its peripheral clock, up to 20 MHz. The receiver
  keeps up with 2 MHz, or 2.5 MHz with an even duty cycle.
- The target moves AUDATA one tick (67 ns at 3.75 MHz) after AUDCK rises. The
  manual allows 40 ns. The setup time before the next rise is still 200 ns.
- The command follows a branch after 4 to 6 cycles, not 2. A cut-off address
  is followed by idle cycles before the next command.
- RAM monitor mode is not built. The sigrok decoder does not read it either.
- The receiver drops an address (`RX_OVERFLOW`) if the host leaves two unread.

Source: Renesas SH7058 hardware manual Rev. 3.0, opened in this session
(section 20 and the AUD timing in 27.3.12). The sigrok decoder's source was
read for its channels and output.
