# dcf77

DCF77 time code (the demodulated pulse signal of the 77.5 kHz transmitter),
both sides: time source (`dcf77_source.cham`) and receiver
(`dcf77_receiver.cham`). Sealed list #25; decoder `dcf77`. Engine only.

Each second starts with a pulse: 100 ms for a 0, 200 ms for a 1. The last
second of a minute has no pulse. Seconds 0 to 58 carry the time of the next
minute in BCD, with three even parity bits.

A tick is 4 ms in both programs: `DIV` 0xEA6000 (60000).

## Source

The pulse output is engine pin 0 (`uo_out[0]` on engine 0), high while the
carrier is reduced. Set `inv` in the route for the other polarity.
`OUT_RIGHT` 1, `AUTOPULL` 1, `PULL_BITS` 32, `SIDE_BASE` 0.

Host words, two in one write for each minute:

| Word | Bits | Meaning |
|---|---|---|
| 0 | 0 | 1: the minute has 61 seconds (leap second) |
| 0 | 31:1 | Seconds 0 to 30 |
| 1 | 27:0 | Seconds 31 to 58 |
| 1 | 28 | Second 59 of a 61 s minute (0) |

The host computes the bits, with the parities. The first minute starts when
its words arrive, so the host sets the phase. The next minute follows without
a gap if its words arrive before the minute ends. The FIFO has room for them
from second 31 on.

## Receiver

The pulse input is engine input 0 (`ui_in[0]`), high while the carrier is
reduced. `IN_RIGHT` 1, `IN_BASE` 0.

RX words, two at the end of every minute (1.35 s after its last pulse):

| Word | Bits | Meaning |
|---|---|---|
| first | 26:0 | Seconds 32 to 58 |
| first | 31:27 | 27: 59 pulses. 28: 60 pulses (leap second). 0: any other count, or the line stayed high. Do not use such a minute |
| second | 31:0 | Seconds 0 to 31 |

A pulse is read 148 ms after its start. A pulse that is over after 40 ms is
noise and is not counted. The host checks the parities.

## Tested

At 60000 times the nominal rate: `DIV` is 1.0, and the sample rate given to
sigrok is 60000 times lower. In
[test_dcf77_chip.py](../../test/test_dcf77_chip.py):

- three minutes in a row with random times, summer and winter time, and a leap
  second. The test checks the start and length of all pulses to 5 ms, sigrok
  reads all fields and parities, and the receiver gets the signal back from
  the pad;
- negative: a signal with pulses up to 36 ms too short or too long, and with
  noise spikes. A flipped minute bit is shown by the parity, in sigrok and in
  the receiver's words. A lost pulse makes the receiver mark the minute as
  bad.

ISA features used: `wait ticks`, timed waits, autopull, 60000 as a divider.

## Limits

- The sigrok decoder does not know leap seconds. It reports the bit of second
  59 as invalid, as the test expects.
- The receiver has no clock of its own. It gives the bits of the last minute,
  not the running second.
- If the host does not read a minute before the next one ends, the receiver
  waits, and marks the minute after that as bad.
- The radio part (77.5 kHz carrier, amplitude and phase modulation) is outside
  the chip.

Source: PTB, "DCF77 time code" (ptb.de), opened in this session after the
programs were written from general knowledge. It confirms the pulse lengths, the
parities, the zone and announcement bits, and the leap second. The positions of
the BCD bits are only in a picture there, so they come from general knowledge
and agree with sigrok. The limits of the receiver (40 ms, 148 ms, 1.35 s) are our
own.
