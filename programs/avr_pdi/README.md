# avr_pdi

Atmel AVR XMEGA Program and Debug Interface (PDI), both sides: programmer
(`pdi_programmer.cham`) and the target's physical layer (`pdi_target.cham`).
Sealed list #33; decoder `avr_pdi`. Engine only.

PDI has a clock, PDI_CLK, on the target's RESET pin, and one data line for both
directions. A frame has 12 bits: start 0, 8 data bits LSB first, even parity,
two stop bits. DATA changes as CLK falls and is read as it rises. A BREAK is 12
zeros.

Both programs use PDI_CLK on engine pin 0 and PDI_DATA on engine pin 1
(`uio[0]` and `uio[1]` with engine 1). Set the input select so that `uio[0]` and
`uio[1]` are engine inputs 0 and 1. `OUT_RIGHT` 1, `IN_RIGHT` 1, `PULL_BITS`
32, `OUT_BASE` 1, `IN_BASE` 1. DATA needs a pull-up or a bus keeper for the
time when nobody drives it.

## Programmer

`SIDE_BASE` 0. A bit is 4 ticks, so `DIV` 0x3C0 gives 1 MHz.

At the start the program holds RESET and DATA high for 8 us, then CLK runs all
the time, and the first frame comes after 20 clocks. The target enables PDI
after 16.

| TX word bits | Meaning |
|---|---|
| 4:0 | Number of line bits to send, less 1 |
| 12:5 | Frames to receive afterwards, 0 to 254. 255 ends the session: CLK stays high and DATA is free |
| 31:13 | The line bits, first bit in bit 13. The last one must be 1 |

| RX word | Meaning |
|---|---|
| bits 7:0, 8, 9 | Data, parity, first stop bit. The host checks the parity |
| `0xFFFFFFFF` | No start bit for 400 clocks. The rest of the answer is given up |

Example: LDCS STATUS is the byte 0x80 with one frame to receive. The line bits
are `0 00000001 1 11`, so the word is `11 | 1 << 5 | 0xF00 << 13`. A BREAK is 12
zeros and a 1. Between two queued words there are 3 idle bits.

## Target

`DIV` 1.0. The program does the enable sequence, frames in both directions,
BREAK and the 100 us clock timeout. The host is the PDI controller: it reads
the request bytes and queues the answer.

| RX word | Meaning |
|---|---|
| bits 7:0, 8, 9 | Data, parity, first stop bit |
| `0x000` | BREAK |
| `0x400` | Link on: 16 clocks with DATA high |
| `0x800` | Link off: no clock for 100 us |

A TX word is the 12 line bits of a frame in bits 11:0. Two queued words go out
without a gap. Queue the answer only when the request is complete.

## Tested

At 1 MHz, in [test_avr_pdi_chip.py](../../test/test_avr_pdi_chip.py):

- programmer: all eight instructions (LDS, LD, STS, ST, LDCS, STCS, REPEAT, KEY)
  on a device model with random addresses and data. The model needs the right
  enable sequence and keeps the guard time (130 bits, then 10). The test covers
  a four-byte answer without gaps, two BREAKs in the middle of an instruction
  and the end of the session. It checks that both sides never drive different
  levels, that DATA is steady around the rising edge, and that CLK never stops
  for 100 us. Sigrok reads all instructions with their values;
- target: link on, requests of one and two bytes without a gap, one-byte and
  two-byte answers, BREAK, link off, and a frame while the link is off. Sigrok
  reads the same waveform;
- negative: wrong parity in both directions, a missing stop bit, an enable
  sequence of 12 clocks, and a request that gets no answer.

ISA features used: `jmp txe` to keep CLK running, side-set, timed edge waits,
`push block` to stretch CLK.

## Limits

- Tested at 1 MHz. PDI allows 10 MHz; the programmer has 4 ticks per bit, so
  3.75 MHz is its upper bound.
- The target does not run instructions itself, and has no guard time setting.
  The time of its answer depends on the host. It does not detect collisions.
- The target drives DATA for the whole answer. A real XMEGA drives it only when
  the bit changes and leaves the rest to its bus keeper.
- Sigrok takes a BREAK after 11 zeros and the twelfth zero for a start bit. It
  then shows one broken frame. Send at least 11 idle bits after the last BREAK
  if sigrok must read what follows. The device does not need them.
- PDI over JTAG is not covered.

Source: Atmel XMEGA AU manual, 8331F, chapter 32, opened in this session after
the programs were written from general knowledge. It confirms the enable
sequence, the frame, BREAK, the clock edges, the guard times and the key.

**What the host has to do, and by when.** The target keeps an answer until it can send
it. So the host of the target has to answer before the programmer gives up.
`pdi_programmer` gives up after 400 clocks, 0.4 ms at 1 MHz. Another programmer may wait
for another time. If the answer is written after that and the next request has been
sent, it goes out as the answer to that request, and nothing tells the host. So look for
new RX words before every answer, and do not answer an old request. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
