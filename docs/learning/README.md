# Learning a Protocol From the Wire

**A public random number invented 1,000 protocols. The chip heard each one on the wire, without its data sheet. For 875 of them it then sent new messages that the inventor's receiver accepted, and refused damaged ones.** The chip is simulated, and the learner is software on the host. In 70 of the 875 no check covers the damage. There the inventor accepts the damaged frames, and the chip has to do the same.

**The same exam then ran over real wires,** with 1,000 new protocols and the frozen design on five FPGA boards: 859 were learned, and the simulation learns 864 of these ([section 13](#13-the-same-on-real-wires)).

One protocol from start to end, in a simulation of the chip, in about a minute (needs Verilator):

```bash
cd tools && python3 -m chameleon.learn dev 3
```

![One protocol, heard, understood and answered](figure.svg)

Protocol 312 of the 1,000, drawn from the recording of the chip ([section 8](#8-one-protocol-in-full)). Sections 1 to 6 were pushed before the number existed, and the rest came after it.

## 1. Who Does What

| Part | Does | Knows |
|---|---|---|
| Inventor | Sends frames, and later judges what comes back | The data sheet, drawn by [draw.py](../../tools/chameleon/protogen/draw.py) from the number |
| Chip | Writes down the time of every edge ([record.cham](../../tools/chameleon/learn/record.cham), a program of 8 instructions), later runs the learned programs | Nothing |
| Learner | Reads those times over SPI and writes a data sheet ([learner.py](../../tools/chameleon/learn/learner.py)). It is software on the host | The family of protocols, not the protocol |
| Compiler | Turns a data sheet into a sender and a receiver for the chip. It is the one of the [random protocols](../random-protocols/README.md), not changed for this | The learned data sheet |

The chip is the Verilog that has been frozen since 2026-12-22 (tag `rtl-freeze-2`), in Verilator. All of this is simulation.

**What the learner gets.** The time stamps of one recording, as the host read them over the SPI pins of the chip, and nothing else: not the data sheet, not the random number or the index, not the values in the frames, not the name of the line code. The recording holds 24 frames of ordinary traffic with payloads of different lengths, in pairs as close together as the data sheet allows. After each pair the line rests for 7.5 ms, so that the host can empty the memory. The sender's clock is off by up to 0.5 %, and every edge moves by up to 5 % of a chip. The chip keeps about 750 edges between two rests. When a pair of frames has more, the learner hears fewer than 24.

**What the learner knows.** The kinds of parts that the inventor uses: the line codes, stuffing, start and stop bits, fields, checks and whitening of [the random protocols](../random-protocols/README.md#1-what-a-protocol-is), with their ranges. It also knows that traffic holds payloads of only zeros or only ones now and then. A quarter of the frames do, as in the tests of the random protocols, and the learner uses them to see whitening.

## 2. The Exam

| Step | Passed if |
|---|---|
| Heard | The learner writes a data sheet, and it reads every recorded frame |
| Speaks | The chip runs the program made from the learned sheet and sends 4 new messages. The inventor's receiver, [wire.receive()](../../tools/chameleon/protogen/wire.py) with the inventor's sheet, accepts each one and reads a payload that was in none of the recorded frames |
| Listens | At the same time the chip hears 8 fresh frames of the inventor, 4 of them with one damaged payload bit. It accepts exactly those that the inventor's receiver accepts. Equal messages get equal values, different ones different values |

Every protocol ends in one of four ways:

- **Learned:** all three steps.
- **Gave up:** the learner says that it does not know, and why. That is not a pass.
- **Wrong:** the learner wrote a sheet, and a later step failed. A crash of the tools counts here too.
- **Refused:** the compiler refuses the learned sheet, and it refuses the inventor's own sheet as well. Most of these lines are too fast for the chip. That is not a pass.

**The two sheets are never compared.** Several data sheets describe the same wire: the names of two symbols can be swapped, a field can be read from the other end, a CRC can have another start value and another final XOR. So nobody can say from the wire which one the inventor wrote, and only the wire is judged.

**What the host says.** It picks random values for the fields of the learned sheet, keeps to payload lengths that it has heard, and takes messages whose last bits are new.

## 3. The Controls

A check counts only if it can fail. Three things have to go wrong, for the first 10 protocols of every 50, if they were learned:

- One detail of the learned sheet is changed: a bit of the head, of a constant or of a check, the length, the stuffing or the parity. The exam has to notice.
- The learned sheet of another protocol takes the exam. The exam has to notice.
- One payload bit is inverted in each frame that the chip sent. The inventor's receiver has to refuse it, if the protocol has a check that covers the bit. This one runs for every learned protocol.

## 4. The Number and the Counting

- **Beacon:** drand quicknet, as in the [public draw](../draw/README.md). One round every 3 seconds.
- **Round: 35208672**, due on 2026-12-28 at 03:43:00 UTC.
- Protocol `i` comes from SHA-256 of the text `randomness/i/count`, for `i` from 1 to 1,000. The traffic and the exam come from the same number.
- The workflow [learning](../../.github/workflows/learning.yaml) starts with the push of these rules. It logs that the round does not exist yet, waits for it, and runs the 1,000 protocols on GitHub's servers.
- The branch `learn-first` holds the rules and the finished learner as they were before the number. It does not move again.
- The result is Learned out of 1,000. Gave up, Wrong and Refused stand next to it. Nothing leaves the list.
- The first complete run counts. If the learner gets better later, the new number stands next to the first one, not in its place. If the run stops because of a mistake in the workflow, the workflow is repaired, the same number runs again, and this page says so.

## 5. Known Before the Number

The learner was written and repaired on protocols from other keys: `dev-learn-1` to `dev-learn-5`, about 1,200 protocols, most of them without the chip. Then the workflow ran all of this once with the key `rehearsal-learn-1`, which no version of the learner had seen ([run 52213790623](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52213790623)): 879 of 1,000 learned, 57 gave up, 11 were wrong, 53 were refused. After it these things changed:

- The host read the chip's memory too late on the fastest lines, which spoiled one recording. It stops earlier now.
- The learner says that it does not know when it sees a CRC that it cannot explain. Before, it wrote a sheet without a check.
- A tie between two places where a stuffed line can begin is settled another way.
- The control changes only details that no other change can make up for. Six of 172 changed sheets had described the same wire as before.

So the expected result is about 880 of 1,000. What is known not to work:

- **Codes with 16 words, and codes with 8 words without a CRC.** The learner finds the words, but not which one means what. It gives up.
- **What the 24 frames do not show.** If all payloads that it hears have an odd length, it cannot know that an even one exists. If a sum never carried into its upper half, two start values fit. Then the learner can be wrong and not know it.
- **Fast lines.** The compiler refuses about 5 of 100 protocols because they are too fast. In the rehearsal the slowest of them had 2,002,950 chips a second.

## 6. Protocols That Exist

Two more tests run beside the 1,000 and add nothing to their count.

- **Ten real protocols.** The data sheets of [known.py](../../tools/chameleon/protogen/known.py) play the inventor, at their real rates. In addition sigrok, which this project did not write, reads what the chip says. Here the messages follow rules that no recording explains: the second byte of a NEC frame is the inverse of the first one, and LIN adds the carry of its sum to the sum. The learner does not know such rules.
- **A real remote control.** [remote.py](../../tools/chameleon/learn/remote.py) plays a public recording of a Kathrein RC674 into the chip, from [sigrok's collection](https://github.com/sigrokproject/sigrok-dumps/tree/master/ir/rc-6/kathrein). Somebody pressed power and the ten digits. The learner gets what the chip wrote down, and then the chip sends messages that are not in the recording. sigrok reads them.

## 7. Results

<!-- results: written by round.py -->

**875 of 1,000 learned. The learner gave up on 64. 7 are wrong. The compiler refuses 54 even with the inventor's data sheet.**

Randomness of round 35208672: `ea541b8d7d51031b82850bf6fc748a96f2a90b47ea212457fb1dcbea2818d07a`. Commit `1b8601d`, [run 52216741353](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52216741353). All rows, each with its learned data sheet: [results.json](results.json).

| Line code | Learned | Gave up | Wrong | Refused | Of |
|---|---|---|---|---|---|
| NRZ | 92 | 0 | 0 | 5 | 97 |
| NRZI | 80 | 0 | 0 | 9 | 89 |
| Manchester | 66 | 0 | 0 | 2 | 68 |
| Biphase | 84 | 0 | 0 | 2 | 86 |
| Miller | 58 | 1 | 0 | 1 | 60 |
| Two pulses | 208 | 2 | 2 | 24 | 236 |
| Random state machine | 181 | 3 | 4 | 5 | 193 |
| Random block code | 106 | 58 | 1 | 6 | 171 |
| **All** | 875 | 64 | 7 | 54 | 1000 |

| Chips a second | Learned | Gave up | Wrong | Refused | Of |
|---|---|---|---|---|---|
| 10,000 to 100,000 | 362 | 24 | 3 | 0 | 389 |
| 100,000 to 500,000 | 248 | 17 | 2 | 0 | 267 |
| 500,000 to 1,000,000 | 101 | 11 | 1 | 0 | 113 |
| 1,000,000 to 2,000,000 | 118 | 3 | 1 | 6 | 128 |
| 2,000,000 to 3,000,000 | 25 | 6 | 0 | 17 | 48 |
| 3,000,000 to 4,000,000 | 21 | 3 | 0 | 31 | 55 |

- **Damaged frames.** Of the 3,500 damaged frames that the learned protocols heard, the inventor's receiver refused 3,120, and the chip refused the same ones. In the others no check covers the damage.
- **Memory.** The two programs of a learned sheet take 129 to 1015 of 1,024 words.
- **Control: a wrong sheet.** One detail of a learned sheet was changed, 178 times. The exam noticed 178.
- **Control: a wrong recording.** The exam got the sheet learned from another protocol, 178 times. It noticed 178.
- **Control: a damaged answer.** One payload bit was inverted in each of the 3,196 frames that the chip sent for a protocol with a check. The inventor's receiver refused 3,079. In the others the check does not notice that bit.

Why the learner gave up, or was wrong:

| Number | What happened |
|---|---|
| 63 | Gave up: a code with more than four words, and nothing tells what they mean. Protocols 33, 55, 66, 73, 101, 114, 135, 154, 171, 190, 209, 211, 250, 309, 314, 317, 343, 359, 360, 374, 381, 396, 415, 420, 439, 448, 450, 467, 476, 480, 506, 511, 513, 519, 526, 541, 560, 562, 565, 582, 602, 699, 701, 709, 736, 748, 776, 779, 782, 785, 804, 814, 833, 867, 876, 900, 913, 932, 933, 962, 964, 983, 994 |
| 1 | Gave up: a CRC that no start value explains. Protocols 550 |
| 5 | Wrong: the inventor refuses a frame; the chip accepts other frames than the inventor. Protocols 2, 115, 208, 226, 596 |
| 1 | Wrong: the payload is not new. Protocols 530 |
| 1 | Wrong: the chip accepts other frames than the inventor. Protocols 738 |

<!-- end of the results -->

## 8. One Protocol in Full

Protocol 312, a random state machine with four states and a 13-bit CRC. It was picked after the run, because its frames are short enough for a picture. The same on your computer, with Verilator: `cd tools && python3 -m chameleon.learn ea541b8d7d51031b82850bf6fc748a96f2a90b47ea212457fb1dcbea2818d07a 312`.

<!-- example: written by figure.py -->

**What the chip heard.** 3,120 edges in 24 frames. The first times, in clocks of 16.7 ns: `0 80 152 308 536 612 688 760 992 1064 1144 1292 ...`. The pauses between them are `80 72 156 228 76 76 72 232 72 80 148 ...`. The learner finds that all of them are multiples of about 76.0 clocks.

**The data sheet that the learner wrote:**

```text
protocol: 789,068 chips/s, line idles high, for 44 chips or more after a frame
Head: 0100111010111010010101, a receiver looks for 1010111010010101
Line code: machine, 1 bit a symbol
  state 0: 0 = 01 (then 0), 1 = 00 (then 1)
  state 1: 0 = 01 (then 0), 1 = 00 (then 2)
  state 2: 0 = 11 (then 1), 1 = 01 (then 3)
  state 3: 0 = 01 (then 1), 1 = 10 (then 3)
  length    5 bits, msb first = units of payload + 3
  payload   8 bits, msb first, 1 to 16 units
  crc      13 bits, msb first, polynomial 0x161, from field 1 on, init 0x8EA, final XOR 0x1FFF
```

**The data sheet of the inventor,** which only the judge has:

```text
protocol: 788,597 chips/s, line idles high, for 44 chips or more after a frame
Head: 0100111010111010, a receiver looks for 10111010
Line code: machine, 1 bit a symbol
  state 0: 0 = 01 (then 0), 1 = 00 (then 3)
  state 1: 0 = 11 (then 3), 1 = 01 (then 2)
  state 2: 0 = 01 (then 3), 1 = 10 (then 2)
  state 3: 0 = 01 (then 0), 1 = 00 (then 1)
  length    8 bits, msb first = units of payload + 3
  payload   8 bits, lsb first, 1 to 16 units
  crc      13 bits, msb first, polynomial 0x161, from field 1 on, init 0x945, final XOR 0x1FFF
```

**The new message.** The host picked `B4 17 E4 A2 F7`, in the terms of the learned sheet. The chip sent it. The inventor's receiver accepts it and reads `2D E8 27 45 EF`, in the terms of its own sheet. No recorded frame had this payload.

<!-- end of the example -->

## 9. The Misses

125 of 1,000 did not pass.

- **64 times the learner gave up.** In 58 of them the line code has 8 or 16 words. The learner finds the words, but the traffic does not tell which bits each one stands for. With 8 words it tries every naming if a CRC tells it which one is right: 19 of those 23 were learned, 3 were refused as too fast, 1 was not found. With 16 words it learned none of 44. In 5 others it found only sheets without a check, and such a code was more likely. In 550 it saw a CRC and could not explain it.
- **54 are too fast for the compiler,** with the inventor's sheet too. The slowest of them has 1,465,612 chips a second.
- **7 are wrong.** The learner believed its sheet, and the wire said no:

| Protocol | What went wrong |
|---|---|
| 2, 208, 226, 596 | The learner did not find the CRC and wrote a sheet without a check. So the chip accepts damaged frames, and its own frames have wrong check bits |
| 115 | A code with 16 words was taken for NRZI with stuffing |
| 738 | All payloads that it heard had an odd length, so it had no way to know how an even length looks. Some of the fresh frames had one |
| 530 | The exam was impossible. A frame has one payload unit of 4 bits, 15 of its 16 values were in the recording, and the exam asks for four new messages. The rule was fixed before the number, so it counts as wrong |

**Is "learned" luck?** The exam has only 12 frames for each protocol. [more.py](more.py) sends 200 more to every learned sheet, half of them damaged, in software and without the chip. 873 of 875 sheets accept exactly what the inventor accepts. The other two, 538 and 875, differ only in frames of lengths that were not in the recording. Then each learned sheet sends 50 more messages of lengths that it has heard, and the inventor's receiver accepts all of them, for 875 of 875.

## 10. Protocols That Exist, After the Run

These tests add nothing to the 1,000. Their job broke in the run that counts, because two programs built the same simulator at once. The job was repaired and ran again later, with the same learner. The job for the 1,000 was not touched.

<!-- real protocols: written by round.py -->

From [run 52221248152](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52221248152), commit `557a0d3`:

| Real protocol | Result | What sigrok or the exam has against it |
|---|---|---|
| `cec` | Wrong | accepts 6 frames, the inventor 8 |
| `dali` | Learned | Nothing |
| `dmx512` | Learned | Nothing |
| `dsi` | Learned | Nothing |
| `ir_nec` | Wrong | sigrok reads [104, 147, 37736, 136, 115, 29576, 252, 214, 55036, 2, 40, 10242, 210, 22, 58 ...; accepts 4 frames, the inventor 8 |
| `ir_rc5` | Learned | Nothing |
| `ir_sirc` | Learned | Nothing |
| `lin` | Wrong | sigrok reads [41, True, 75, 15, 177, 40, 100, 123, 225, 225, 94, 123, 221, 83, 155, 9, 173 ... |
| `qi` | Learned | Nothing |
| `sbus_futaba` | Learned | Nothing |

The remote control: 1,602 edges, 24 frames, 11 of them different. What sigrok reads in the recording, and the values that the chip reads with the learned sheet, once for each message:

```text
Field: 6 Toggle: 0 Address: 8046 Data: 800C                0 3
Field: 6 Toggle: 0 Address: 8046 Data: 1                   1 E
Field: 6 Toggle: 0 Address: 8046 Data: 8002                0 D
Field: 6 Toggle: 0 Address: 8046 Data: 3                   1 C
Field: 6 Toggle: 0 Address: 8046 Data: 8004                0 B
Field: 6 Toggle: 0 Address: 8046 Data: 5                   1 A
Field: 6 Toggle: 0 Address: 8046 Data: 8006                0 9
Field: 6 Toggle: 0 Address: 8046 Data: 7                   1 8
Field: 6 Toggle: 0 Address: 8046 Data: 8008                0 7
Field: 6 Toggle: 0 Address: 8046 Data: 9                   1 6
Field: 6 Toggle: 0 Address: 8046 Data: 8000                0 F
```

What the host told the chip to send, and what sigrok reads on the wire:

```text
0 4              Field: 6 Toggle: 0 Address: 8046 Data: 800B
1 2              Field: 6 Toggle: 0 Address: 8046 Data: D
1 5              Field: 6 Toggle: 0 Address: 8046 Data: A
0 1              Field: 6 Toggle: 0 Address: 8046 Data: 800E
```

<!-- end of the real protocols -->

- **The remote control:** the four new messages have the key codes B, D, A and E, which nobody pressed. sigrok shows the toggle bit as the highest bit of `Data`. The learned sheet has it as a value of its own, and counts the keys backwards.
- **NEC:** the learner took the two inverse bytes for one check over the message. The host then sent addresses that are not followed by their inverse, and sigrok reads those as NEC messages with a 16-bit address.
- **LIN:** the sum adds its own carry, which no part of a data sheet describes. The learned sheet has no check, so the chip sends checksums that do not fit, and sigrok does not read back what was sent.
- **CEC:** the chip speaks it and sigrok reads every message. But two bits of each block were the same in all frames, and the learned sheet insists on them. The inventor also accepts frames where they are damaged.

## 11. How Fast a Line May Be

`python3 -m chameleon.learn.record` from `tools/` plays 5,000 edges at each rate and counts what the chip wrote down.

| Clocks a chip | Chips a second | Edges lost of 5,000 | Largest error of a time, in clocks |
|---|---|---|---|
| 15 | 4,000,000 | 0 | 3 |
| 13 | 4,615,385 | 0 | 3 |
| 12 | 5,000,000 | 0 | 0 |
| 11.5 | 5,217,391 | 0 | 7 |
| 11 | 5,454,545 | 16 | |
| 10 | 6,000,000 | 212 | |

**Recording works up to 5,000,000 chips a second,** with a chip of 12 clocks. The fastest protocol of the draw has 4,000,000. The memory is the other limit: about 750 edges between two rests of the line on the fastest lines. The host reads the memory while it fills, so a slow line can go on.

## 12. What This Does Not Show

- **It is a simulation** of the frozen Verilog, with clean levels. No wire, no noise, no chip. Section 13 has real wires, but short ones.
- **The learner is not on the chip.** The chip writes down edges, and later runs programs. All the thinking is Python on the host.
- **The learner knows the family.** It was written by the same author as the draw, for the parts that the draw uses. A protocol with another kind of part is not learned, or is learned wrong: see NEC and LIN above, and the second remote control below.
- **The traffic helps.** A quarter of the frames carry only zeros or only ones. The line rests for 7.5 ms after every second frame. Real traffic does not promise either.
- **One wire, one direction, no clock line.** There is no protocol with an answer or an address, and nothing about what a message means.
- **New messages have lengths that were heard.** The chip was never asked to send another one.
- **The host knows all 24 frames that were sent** when it picks messages, also those that the memory missed. It uses them to avoid old payloads and to pick lengths. That matters only for the 60 protocols of which it heard fewer than 24, and 50 of these were learned.
- **24 frames are few.** What did not happen in them cannot be known, and the learner does not warn about it.
- **The exam is small:** 4 new messages and 8 fresh frames for each protocol. The 200 frames of [section 9](#9-the-misses) say that this is rare, but they did not run on the chip.
- **A second remote control did not work.** In a [recording of a Philips remote](https://github.com/sigrokproject/sigrok-dumps/tree/master/ir/rc-6) one bit is twice as long as the others, which no part of the family describes. The learner did not say so. It wrote a sheet that reads the recording, and in what the chip then sends sigrok finds no address and no data (`python3 -m chameleon.learn.remote philips`).

## 13. The Same on Real Wires

On 2026-12-29 the exam of sections 1 to 3 ran on five borrowed FPGA boards that hold the frozen design. The inventor was a Raspberry Pi with its own clock, on two wires. The rules were pushed first, then a new public number drew 1,000 new protocols. Learner, compiler and judge were the files of the first run.

| | Learned | Gave up | Wrong | Too fast |
|---|---|---|---|---|
| Five boards, real wires | **859** | 69 | 14 | 58 |
| The same 1,000 in simulation | 864 | 67 | 12 | 57 |

For 994 of the 1,000 both end the same way. The other six, the rules and what differs from the simulation are on the [page of the boards](../../fpga/acorn/README.md#what-counts-for-learning-from-a-real-wire-written-before-its-number). The two counts of learned protocols, 875 and 859, come from different numbers and are never added.
