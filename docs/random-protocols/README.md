# Random Protocols

Everybody chooses the protocols of a demo. Here nobody does. A public random number invents 1,000 protocols that never existed, and a compiler turns the data sheet of each into two programs for the chip, a sender and a receiver. The hardware has been frozen since 2026-12-22 (tag `rtl-freeze-2`).

**927 of the 1,000 pass, none fails, and 73 are refused as too fast ([section 7](#7-results)).** Sections 1 to 6 were pushed before the number existed. Section 7 on came after it.

## 1. What a Protocol Is

One wire, one direction, no clock line. A frame is a head, some fields, then an idle line. Every item below is drawn at random, with the ranges and weights in [draw.py](../../tools/chameleon/protogen/draw.py).

| Part | What is drawn |
|---|---|
| Rate | 10,000 to 4,000,000 chips a second, even on a log scale. A chip is the shortest time the line holds a level |
| Idle line | Low or high, for at least 20 to 150 chips after a frame |
| Head | 8 to 32 random chips. A receiver may look for the last 8 to 16 |
| Line code | NRZ, NRZI, Manchester, both kinds of biphase, Miller, two pulses of random lengths, a random block code (2 to 4 bits as 3 to 6 chips), or a random state machine (2 to 4 states, 2 or 3 chips a bit) |
| Stuffing | With NRZ and NRZI: one opposite bit after 3 to 7 equal ones |
| Bits around a unit | Start, stop and parity bits: for NRZ without stuffing always, for others in 20 % |
| Fields | Up to 2 constants or host values of 1 to 12 bits, a length, a payload of 1 to 32 units of 4 to 16 bits, a check, a closing constant. Each with its own bit order |
| Check | 60 % a CRC of 4 to 32 bits with random polynomial, start value and final XOR. 20 % a sum, 10 % an XOR, 10 % none. Over the whole frame or over the payload |
| Whitening | In 20 %: an LFSR of 5 to 16 bits over the payload |

A draw is a protocol only if a receiver can exist: the symbols can be told apart, the head cannot be found too early, and no data keeps the line still for more than 10 chips. Otherwise the same random stream draws again. `check()` in [sheet.py](../../tools/chameleon/protogen/sheet.py) decides that. It knows nothing about the chip or the compiler.

## 2. The Number

- **Beacon:** drand quicknet, as in the [public draw](../draw/README.md). One round every 3 seconds.
- **Round: 35171092**, due on 2026-12-26 at 20:24:00 UTC.
- Protocol `i` comes from SHA-256 of the text `randomness/i/count`, for `i` from 1 to 1,000. The payloads of its test come from the same number.
- The workflow [random protocols](../../.github/workflows/random-protocols.yaml) starts with the push of these rules. It logs that the round does not exist yet, waits for it, and runs the 1,000 protocols on GitHub's servers.

## 3. The Test

Verilator runs the Verilog that was frozen, [src/chameleon.v](../../src/chameleon.v). The [bench](../../tools/chameleon/protogen/bench.py) reaches the chip only through its pins: the host's SPI, one input and one output. One chip sends and receives at the same time.

- **Sending.** Four frames. Every edge has to be in its place, the frames have to equal those of the judge, and the judge has to read the values back.
- **Receiving.** Two frames as close as the data sheet allows. Then a frame with one damaged payload bit and a good one right behind it. The sender's clock is off by up to 0.5 % and every edge by up to 5 % of a chip. The chip has to report exactly what the judge reads. A damaged frame that the judge refuses must not be reported.

The [judge](../../tools/chameleon/protogen/wire.py) is a sender and a receiver in plain Python. It works from the data sheet and shares no code with the compiler except the reading of the sheet.

## 4. Counting

- **Pass:** both directions, with nothing wrong.
- **Fail:** anything else, a crash of the tools too.
- **Refused:** the compiler says that the protocol does not fit the chip, and why. That is no pass.

The result is passes out of 1,000. Nothing leaves the list, and no protocol runs twice. The first complete run counts. If the compiler gets better later, the new number stands next to the first one, not in its place.

## 5. Who Checks the Judge

The same author wrote the draw, the compiler and the judge, so they could share a mistake about what a data sheet means. Two things speak against that:

- **Real protocols.** [known.py](../../tools/chameleon/protogen/known.py) describes ten existing protocols as data sheets: NEC, SIRC and RC-5 remote controls, DALI, DSI, LIN, DMX512, S.Bus, HDMI CEC and Qi. They go through the same compiler and the same bench at their real rates, and sigrok, which this project did not write, reads the wire. They have been in the library before and add to no count.
- **A control.** The compiler gets a data sheet with one detail changed, the judge keeps the right one. The bench has to notice in both directions. The run does this for 200 of the protocols.

## 6. Known Before the Draw

The compiler was tried on the chip with about 1,600 protocols from other keys (`dev`, `rehearsal`, `control`). At the end none of them failed. Of 4,000 that were only compiled, 6 % were refused, all because the line was too fast. So the expected result is about 940 of 1,000, and the open question is whether one of them fails.

What this does not show:

- The space of protocols is ours. It has no second wire, no answer inside a frame, no collision and no analog level. The library has protocols with all of these except the last, written by hand.
- It is a simulation of the RTL, not of the gates and not of a chip.

<!-- results: written by round.py -->

## 7. Results

**927 of 1,000 pass. 0 fail. 73 are refused.**

Randomness of round 35171092: `0457dd308d3e174ac74adeed65441ce39666db8883216cdb286645d115f99781`. Commit `379a16e`, [run 52001653000](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52001653000). All rows: [results.json](results.json).

| Line code | Pass | Fail | Refused |
|---|---|---|---|
| NRZ | 108 | 0 | 4 |
| NRZI | 86 | 0 | 6 |
| Manchester | 89 | 0 | 3 |
| Biphase | 79 | 0 | 6 |
| Miller | 48 | 0 | 3 |
| Two pulses | 189 | 0 | 33 |
| Random state machine | 187 | 0 | 8 |
| Random block code | 141 | 0 | 10 |

| Chips a second | Pass | Fail | Refused |
|---|---|---|---|
| 10,000 to 100,000 | 365 | 0 | 0 |
| 100,000 to 500,000 | 281 | 0 | 0 |
| 500,000 to 1,000,000 | 119 | 0 | 0 |
| 1,000,000 to 2,000,000 | 110 | 0 | 13 |
| 2,000,000 to 3,000,000 | 34 | 0 | 27 |
| 3,000,000 to 4,000,000 | 18 | 0 | 33 |

- **Refused:** 73 for speed. The slowest of them has 1,429,474 chips a second.
- **Damaged frames:** the judge refuses 834 of 927, and so does the chip. In the others no check covers the damage, and the chip reports what the judge reads.
- **Memory:** 131 to 1014 of 1,024 words for both programs and their tables, half of them below 418.
- **Control:** a changed data sheet was noticed in both directions 191 times of 191.

The first two protocols that the number made:

```text
Protocol 1: 509,420 chips/s, line idles low, for 53 chips or more after a frame
Head: 11111011111, a receiver looks for 11111011111
Line code: 4b6b, 4 bits a symbol
  state 0: 0000 = 111010, 0001 = 111101, 0010 = 010101, 0011 = 110111, 0100 = 011100, 0101 = 010001, 0110 = 001101, 0111 = 000111, 1000 = 011011, 1001 = 010010, 1010 = 100110, 1011 = 001010, 1100 = 001000, 1101 = 100011, 1110 = 001011, 1111 = 110000
  const     8 bits, lsb first = 0x30
  length   12 bits, msb first = units of payload + 3
  const     8 bits, lsb first = 0x9D
  payload   8 bits, msb first, 1 to 5 units
  crc      28 bits, msb first, polynomial 0xD7F700F, from field 1 on, init 0x208E389, final XOR 0xFFFFFFF
  const     8 bits, lsb first = 0xF9
```

```text
Protocol 2: 15,901 chips/s, line idles high, for 145 chips or more after a frame
Head: 010100001011100010100, a receiver looks for 00010100
Line code: biphase, 1 bit a symbol
  state 0: 0 = 10 (then 0), 1 = 11 (then 1)
  state 1: 0 = 01 (then 1), 1 = 00 (then 0)
  length   10 bits, lsb first = units of payload + 3
  payload   7 bits, lsb first, 1 to 24 units
  crc      21 bits, msb first, polynomial 0x1457CB, from field 1 on, init 0x27AE7, final XOR 0x6EBB5
  const     1 bits, lsb first = 0x0
```
## 8. After the Run

- **Order of events.** GitHub received the push of `379a16e` at 20:06:45 UTC on 2026-12-26. The first job of [the run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52001653000) asked three relays for round 35171092 at 20:06:53, and none had it. All three had it at 20:24:11, with the same value. Its signature fits the public key of the beacon, by the check in [docs/draw/verify.py](../draw/verify.py).
- **The control** ran on 200 protocols. Nine had no detail that could be changed or were refused, so 191 count.
- **Ten more rounds.** Four frames in each direction are few. So each of the 927 ran ten more times, with other values, another clock error and other edges: 9,270 rounds, 37,080 frames sent, 16.9 billion clocks of the chip, and no failure ([run 52005777444](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52005777444)). The same run repeated the first test, with the same result in every row.
- **On the netlist.** Ten of the protocols pass on the routed netlist of the frozen chip, without delays, in another simulator (Icarus) and with the same judge: numbers 1, 106, 201, 301, 401, 501, 602, 705, 801 and 901 ([run 52004404242](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52004404242)). The rule was fixed before that run: in each hundred, the first that passed at RTL within 300,000 clocks. A slow line would take days at this level.
- **A second judge.** A session that had seen neither this compiler nor this judge built circuits from the data sheets, and all 927 agree ([judge/](../../judge/README.md)). It found a gap in the compiled receivers: they never read the lane's flag for a wrong stuffed bit, so a frame with noise in just that bit is accepted. No value is wrong. The compiler stays as it is, because its version belongs to the result.
- **In a browser.** The website has the draw, the compiler and the chip in JavaScript ([invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#invent)). [test_invent.py](../../playground/test_invent.py) compares 600 protocols with this compiler, word for word. A number from 1 to 1000 on that page brings back one of these protocols.
